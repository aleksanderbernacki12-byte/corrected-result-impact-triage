from enum import Enum


class MaterialityStatus(str, Enum):
    MATERIAL = "MATERIAL"
    IMMATERIAL = "IMMATERIAL"
    INDETERMINATE = "INDETERMINATE"
    NON_REPLAYABLE = "NON_REPLAYABLE"
