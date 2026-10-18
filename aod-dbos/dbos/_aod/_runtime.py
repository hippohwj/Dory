"""AoD Runtime: AoD inside one DBOS process (design §2.4, §6).

DBOS.launch() creates it when DBOSConfig has an "aod" entry. DBOS calls it
from three dispatch points and nowhere else:

    workflow body of @DBOS.workflow(aod=True)   → AodRuntime.run
    @ds.transaction() called in an AoD round     → DBOSContext.aod.call_db
    @DBOS.step(aod=...) called in an AoD round   → DBOSContext.aod.call_compute
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from ._binding import DatabaseBinding
from ._codec import Canonicalizer, Projector, TaggedJsonCodec
from ._config import AodConfig, AodSettings
from ._errors import AodError, Reason
from ._lifecycle import LifecycleController
from ._memo import InMemoryMemoStore
from ._requests import InMemoryRequestManager
from ._types import AodWorkflowOptions, RequestStatus, WorkflowSpec

if TYPE_CHECKING:
    from .._context import DBOSContext

# Semantic projection rules (§7.2), registered with aod.register_projection
# before or after launch.
projector = Projector()


class AodRuntime:
    def __init__(self, settings: AodSettings, *, executor_id: str) -> None:
        config = AodConfig.from_settings(settings)
        self.config = config
        self._canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=config.max_input_bytes,
            max_result_bytes=config.max_result_bytes,
        )
        # FAKE: the request and memo stores are in memory; the real ones are
        # the aod_meta tables on the business database (Appendix B).
        self._requests = InMemoryRequestManager(config, self._canon.digest)
        self._memo = InMemoryMemoStore(self._requests)
        self._binding = DatabaseBinding(config, canon=self._canon, requests=self._requests)
        self._controller = LifecycleController(
            config=config,
            binding=self._binding,
            memo=self._memo,
            requests=self._requests,
            canon=self._canon,
            executor_id=executor_id,
        )

    def run(
        self,
        ctx: DBOSContext,
        name: str,
        body: Callable[..., Any],
        options: AodWorkflowOptions,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Run an AoD workflow's body as the request ctx.workflow_id and
        return its committed result, or raise AodError. Called by DBOS in
        place of the body, every time DBOS runs the workflow."""
        if ctx.aod is not None:
            raise AodError(Reason.UNSUPPORTED, "nested AoD workflows (§1.3)")
        spec = WorkflowSpec(name, body, tuple(options.get("business_errors", ())))
        return self._controller.run(spec, ctx.workflow_id, args, dict(kwargs), ctx)

    def cancel(self, request_id: str) -> RequestStatus:
        """Bump the epoch so that a running executor can no longer commit
        (§8.2). Called by DBOS.cancel_workflow; a committed request stays
        as it is."""
        return self._requests.cancel(request_id)

    def migrate(self) -> None:
        self._binding.migrate()

    def destroy(self) -> None:
        self._binding.dispose()
