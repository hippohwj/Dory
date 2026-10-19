"""AoD Runtime: AoD inside one DBOS process (design §2.4, §6).

DBOS.launch() creates it when DBOSConfig has an "aod" entry. DBOS calls AoD
from three places and nowhere else:

    the function of an @DBOS.workflow(aod=True) workflow  → AodRuntime.run
    SQLAlchemyDatasource.run_tx_step in an AoD attempt     → DBOSContext.aod.run_tx_step
    the @DBOS.step wrapper, DBOS.run_step in an attempt    → DBOSContext.aod.run_step
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from ._binding import DatabaseBinding
from ._codec import Canonicalizer, Projector, TaggedJsonCodec
from ._config import AodConfig, AodSettings
from ._errors import AodError, Reason
from ._lifecycle import LifecycleController
from ._status import InMemoryWorkflowStatusStore
from ._step_outputs import InMemoryStepOutputStore
from ._types import AodWorkflowOptions, WorkflowSpec, WorkflowStatusString

if TYPE_CHECKING:
    from .._context import DBOSContext

# Semantic projection rules (§7.2), registered with aod.register_projection
# before or after launch.
projector = Projector()


class AodRuntime:
    def __init__(self, settings: AodSettings) -> None:
        config = AodConfig.from_settings(settings)
        self.config = config
        self._canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=config.max_input_bytes,
            max_result_bytes=config.max_result_bytes,
        )
        # FAKE: the workflow status and step outputs are in memory; the real
        # stores are the aod_meta tables on the business database (Appendix B).
        self._status = InMemoryWorkflowStatusStore(config, self._canon.digest)
        self._outputs = InMemoryStepOutputStore(self._status)
        self._binding = DatabaseBinding(config, canon=self._canon, status=self._status)
        self._controller = LifecycleController(
            config=config,
            binding=self._binding,
            outputs=self._outputs,
            status=self._status,
            canon=self._canon,
        )

    def run(
        self,
        ctx: DBOSContext,
        name: str,
        function: Callable[..., Any],
        options: AodWorkflowOptions,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Run the AoD workflow ctx.workflow_id and return its committed
        output, or raise AodError. Called by DBOS in place of the workflow
        function, every time DBOS runs the workflow."""
        if ctx.aod is not None:
            raise AodError(Reason.UNSUPPORTED, "nested AoD workflows (§1.3)")
        spec = WorkflowSpec(name, function, tuple(options.get("business_errors", ())))
        return self._controller.run(spec, ctx.workflow_id, args, dict(kwargs), ctx)

    def cancel(self, workflow_id: str) -> WorkflowStatusString:
        """Mark the workflow CANCELLED in aod_meta.workflow_status, so that no
        execution of it can commit any more (§8.2). Called by
        DBOS.cancel_workflow; a finished workflow stays as it is."""
        return self._status.cancel(workflow_id)

    def migrate(self) -> None:
        self._binding.migrate()

    def destroy(self) -> None:
        self._binding.dispose()
