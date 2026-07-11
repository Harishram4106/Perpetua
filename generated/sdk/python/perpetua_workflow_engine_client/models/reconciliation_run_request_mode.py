from enum import StrEnum


class ReconciliationRunRequestMode(StrEnum):
    DIAGNOSE = "diagnose"
    REPAIR = "repair"

    def __str__(self) -> str:
        return str(self.value)
