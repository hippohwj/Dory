from collections import Counter

from tau2.domains.airline.environment import get_tasks

tasks = get_tasks(task_split_name=None)

write_tasks = [
    task.id
    for task in tasks
    if any(
        action.name == "update_reservation_flights"
        for action in task.evaluation_criteria.actions
    )
]

print(write_tasks)
