from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="TaskSchema")


@_attrs_define
class TaskSchema:
    """
    Attributes:
        id (UUID):
        task_type (str):
        status (str):
        attempt (int):
        related_seq (int | None):
        claimed_by (None | str):
        claimed_at (datetime.datetime | None):
        lease_expires_at (datetime.datetime | None):
        last_heartbeat_at (datetime.datetime | None):
        available_at (datetime.datetime | None):
        created_at (datetime.datetime):
    """

    id: UUID
    task_type: str
    status: str
    attempt: int
    related_seq: int | None
    claimed_by: None | str
    claimed_at: datetime.datetime | None
    lease_expires_at: datetime.datetime | None
    last_heartbeat_at: datetime.datetime | None
    available_at: datetime.datetime | None
    created_at: datetime.datetime
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = str(self.id)

        task_type = self.task_type

        status = self.status

        attempt = self.attempt

        related_seq: int | None
        related_seq = self.related_seq

        claimed_by: None | str
        claimed_by = self.claimed_by

        claimed_at: None | str
        if isinstance(self.claimed_at, datetime.datetime):
            claimed_at = self.claimed_at.isoformat()
        else:
            claimed_at = self.claimed_at

        lease_expires_at: None | str
        if isinstance(self.lease_expires_at, datetime.datetime):
            lease_expires_at = self.lease_expires_at.isoformat()
        else:
            lease_expires_at = self.lease_expires_at

        last_heartbeat_at: None | str
        if isinstance(self.last_heartbeat_at, datetime.datetime):
            last_heartbeat_at = self.last_heartbeat_at.isoformat()
        else:
            last_heartbeat_at = self.last_heartbeat_at

        available_at: None | str
        if isinstance(self.available_at, datetime.datetime):
            available_at = self.available_at.isoformat()
        else:
            available_at = self.available_at

        created_at = self.created_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "task_type": task_type,
                "status": status,
                "attempt": attempt,
                "related_seq": related_seq,
                "claimed_by": claimed_by,
                "claimed_at": claimed_at,
                "lease_expires_at": lease_expires_at,
                "last_heartbeat_at": last_heartbeat_at,
                "available_at": available_at,
                "created_at": created_at,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = UUID(d.pop("id"))

        task_type = d.pop("task_type")

        status = d.pop("status")

        attempt = d.pop("attempt")

        def _parse_related_seq(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        related_seq = _parse_related_seq(d.pop("related_seq"))

        def _parse_claimed_by(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        claimed_by = _parse_claimed_by(d.pop("claimed_by"))

        def _parse_claimed_at(data: object) -> datetime.datetime | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                claimed_at_type_0 = datetime.datetime.fromisoformat(data)

                return claimed_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None, data)

        claimed_at = _parse_claimed_at(d.pop("claimed_at"))

        def _parse_lease_expires_at(data: object) -> datetime.datetime | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                lease_expires_at_type_0 = datetime.datetime.fromisoformat(data)

                return lease_expires_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None, data)

        lease_expires_at = _parse_lease_expires_at(d.pop("lease_expires_at"))

        def _parse_last_heartbeat_at(data: object) -> datetime.datetime | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                last_heartbeat_at_type_0 = datetime.datetime.fromisoformat(data)

                return last_heartbeat_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None, data)

        last_heartbeat_at = _parse_last_heartbeat_at(d.pop("last_heartbeat_at"))

        def _parse_available_at(data: object) -> datetime.datetime | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                available_at_type_0 = datetime.datetime.fromisoformat(data)

                return available_at_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None, data)

        available_at = _parse_available_at(d.pop("available_at"))

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        task_schema = cls(
            id=id,
            task_type=task_type,
            status=status,
            attempt=attempt,
            related_seq=related_seq,
            claimed_by=claimed_by,
            claimed_at=claimed_at,
            lease_expires_at=lease_expires_at,
            last_heartbeat_at=last_heartbeat_at,
            available_at=available_at,
            created_at=created_at,
        )

        task_schema.additional_properties = d
        return task_schema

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
