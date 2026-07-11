from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DiagnosisSchema")


@_attrs_define
class DiagnosisSchema:
    """Derived operational diagnosis for an execution.

    Attributes:
        health (str):
        derived_state (str):
        derived_reason (str):
        admin_actions (list[str]):
        affected_task_id (None | Unset | UUID):
        severity (str | Unset):  Default: 'INFO'.
        repairability (str | Unset):  Default: 'IRREPARABLE'.
    """

    health: str
    derived_state: str
    derived_reason: str
    admin_actions: list[str]
    affected_task_id: None | Unset | UUID = UNSET
    severity: str | Unset = "INFO"
    repairability: str | Unset = "IRREPARABLE"
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        health = self.health

        derived_state = self.derived_state

        derived_reason = self.derived_reason

        admin_actions = self.admin_actions

        affected_task_id: None | str | Unset
        if isinstance(self.affected_task_id, Unset):
            affected_task_id = UNSET
        elif isinstance(self.affected_task_id, UUID):
            affected_task_id = str(self.affected_task_id)
        else:
            affected_task_id = self.affected_task_id

        severity = self.severity

        repairability = self.repairability

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "health": health,
                "derived_state": derived_state,
                "derived_reason": derived_reason,
                "admin_actions": admin_actions,
            }
        )
        if affected_task_id is not UNSET:
            field_dict["affected_task_id"] = affected_task_id
        if severity is not UNSET:
            field_dict["severity"] = severity
        if repairability is not UNSET:
            field_dict["repairability"] = repairability

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        health = d.pop("health")

        derived_state = d.pop("derived_state")

        derived_reason = d.pop("derived_reason")

        admin_actions = cast(list[str], d.pop("admin_actions"))

        def _parse_affected_task_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                affected_task_id_type_0 = UUID(data)

                return affected_task_id_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | Unset | UUID, data)

        affected_task_id = _parse_affected_task_id(d.pop("affected_task_id", UNSET))

        severity = d.pop("severity", UNSET)

        repairability = d.pop("repairability", UNSET)

        diagnosis_schema = cls(
            health=health,
            derived_state=derived_state,
            derived_reason=derived_reason,
            admin_actions=admin_actions,
            affected_task_id=affected_task_id,
            severity=severity,
            repairability=repairability,
        )

        diagnosis_schema.additional_properties = d
        return diagnosis_schema

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
