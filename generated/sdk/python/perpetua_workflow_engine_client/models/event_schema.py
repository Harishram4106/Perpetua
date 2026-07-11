from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

if TYPE_CHECKING:
    from ..models.event_schema_payload import EventSchemaPayload


T = TypeVar("T", bound="EventSchema")


@_attrs_define
class EventSchema:
    """
    Attributes:
        id (UUID):
        seq (int):
        event_type (str):
        payload (EventSchemaPayload):
        created_at (datetime.datetime):
    """

    id: UUID
    seq: int
    event_type: str
    payload: EventSchemaPayload
    created_at: datetime.datetime
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = str(self.id)

        seq = self.seq

        event_type = self.event_type

        payload = self.payload.to_dict()

        created_at = self.created_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "seq": seq,
                "event_type": event_type,
                "payload": payload,
                "created_at": created_at,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.event_schema_payload import EventSchemaPayload

        d = dict(src_dict)
        id = UUID(d.pop("id"))

        seq = d.pop("seq")

        event_type = d.pop("event_type")

        payload = EventSchemaPayload.from_dict(d.pop("payload"))

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        event_schema = cls(
            id=id,
            seq=seq,
            event_type=event_type,
            payload=payload,
            created_at=created_at,
        )

        event_schema.additional_properties = d
        return event_schema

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
