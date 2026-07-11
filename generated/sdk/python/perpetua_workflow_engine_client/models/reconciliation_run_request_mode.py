from enum import Enum


class ReconciliationRunRequestMode(str, Enum):
    DIAGNOSE = "diagnose"
    REPAIR = "repair"

    def __str__(self) -> str:
        return str(self.value)
