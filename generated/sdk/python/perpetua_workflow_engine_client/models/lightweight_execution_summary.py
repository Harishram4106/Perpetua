from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LightweightExecutionSummary")


@_attrs_define
class LightweightExecutionSummary:
    """
    Attributes:
        id (UUID):
        workflow_type (str):
        workflow_version (str):
        status (str):
        created_at (datetime.datetime):
        current_seq (int):
        deadline_at (datetime.datetime | None | Unset):
        cancel_requested_at (datetime.datetime | None | Unset):
        terminal_reason (None | str | Unset):
    """

    id: UUID
    workflow_type: str
    workflow_version: str
    status: str
    created_at: datetime.datetime
    current_seq: int
    deadline_at: datetime.datetime | None | Unset = UNSET
    cancel_requested_at: datetime.datetime | None | Unset = UNSET
    terminal_reason: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = str(self.id)

        workflow_type = self.workflow_type

        workflow_version = self.workflow_version

        status = self.status

        created_at = self.created_at.isoformat()

        current_seq = self.current_seq

        deadline_at: None | str | Unset
        if isinstance(self.deadline_at, Unset):
            deadline_at = UNSET
        elif isinstance(self.deadline_at, datetime.datetime):
            deadline_at = self.deadline_at.isoformat()
        else:
            deadline_at = self.deadline_at

        cancel_requested_at: None | str | Unset
        if isinstance(self.cancel_requested_at, Unset):
            cancel_requested_at = UNSET
        elif isinstance(self.cancel_requested_at, datetime.datetime):
            cancel_requested_at = self.cancel_requested_at.isoformat()
        else:
            cancel_requested_at = self.cancel_requested_at

        terminal_reason: None | str | Unset
        if isinstance(self.terminal_reason, Unset):
            terminal_reason = UNSET
        else:
            terminal_reason = self.terminal_reason

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "workflow_type": workflow_type,
                "workflow_version": workflow_version,
                "status": status,
                "created_at": created_at,
                "current_seq": current_seq,
            }
        )
        if deadline_at is not UNSET:
            field_dict["deadline_at"] = deadline_at
        if cancel_requested_at is not UNSET:
            field_dict["cancel_requested_at"] = cancel_requested_at
        if terminal_reason is not UNSET:
            field_dict["terminal_reason"] = terminal_reason

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = UUID(d.pop("id"))

        workflow_type = d.pop("workflow_type")

        workflow_version = d.pop("workflow_version")

        status = d.pop("status")

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        current_seq = d.pop("current_seq")

        def _parse_deadline_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                deadline_at_type_0 = datetime.datetime.fromisoformat(data)

                return deadline_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None | Unset, data)

        deadline_at = _parse_deadline_at(d.pop("deadline_at", UNSET))

        def _parse_cancel_requested_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                cancel_requested_at_type_0 = datetime.datetime.fromisoformat(data)

                return cancel_requested_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None | Unset, data)

        cancel_requested_at = _parse_cancel_requested_at(d.pop("cancel_requested_at", UNSET))

        def _parse_terminal_reason(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        terminal_reason = _parse_terminal_reason(d.pop("terminal_reason", UNSET))

        lightweight_execution_summary = cls(
            id=id,
            workflow_type=workflow_type,
            workflow_version=workflow_version,
            status=status,
            created_at=created_at,
            current_seq=current_seq,
            deadline_at=deadline_at,
            cancel_requested_at=cancel_requested_at,
            terminal_reason=terminal_reason,
        )

        lightweight_execution_summary.additional_properties = d
        return lightweight_execution_summary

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
