"""The one rule every weighted set obeys: graded weights total exactly the target.

Shared by lab rubrics (target = the scheme's ``target_percent``, 100 unless an
authored lab shares its assignment with a quiz) and assignment questions
(target 100), so both say no the same way.
"""

from fastapi import HTTPException, status


def validate_weights(total: int, target: int = 100) -> None:
    if total != target:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "weights_must_total_100" if target == 100 else "weights_must_total_target",
                "total": total,
                "target": target,
            },
        )
