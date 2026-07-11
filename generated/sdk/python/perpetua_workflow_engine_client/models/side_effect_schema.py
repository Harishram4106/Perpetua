from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

if TYPE_CHECKING:
    from ..models.side_effect_schema_payload import SideEffectSchemaPayload
    from ..models.side_effect_schema_result_type_0 import SideEffectSchemaResultType0


T = TypeVar("T", bound="SideEffectSchema")


@_attrs_define
class SideEffectSchema:
    """
    Attributes:
        id (UUID):
        idempotency_key (str):
        status (str):
        target (str):
        payload (SideEffectSchemaPayload):
        result (None | SideEffectSchemaResultType0):
        attempt (int):
        last_error (None | str):
        lease_expires_at (datetime.datetime | None):
        created_at (datetime.datetime):
    """

    id: UUID
    idempotency_key: str
    status: str
    target: str
    payload: SideEffectSchemaPayload
    result: None | SideEffectSchemaResultType0
    attempt: int
    last_error: None | str
    lease_expires_at: datetime.datetime | None
    created_at: datetime.datetime
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.side_effect_schema_result_type_0 import SideEffectSchemaResultType0

        id = str(self.id)

        idempotency_key = self.idempotency_key

        status = self.status

        target = self.target

        payload = self.payload.to_dict()

        result: dict[str, Any] | None
        if isinstance(self.result, SideEffectSchemaResultType0):
            result = self.result.to_dict()
        else:
            result = self.result

        attempt = self.attempt

        last_error: None | str
        last_error = self.last_error

        lease_expires_at: None | str
        if isinstance(self.lease_expires_at, datetime.datetime):
            lease_expires_at = self.lease_expires_at.isoformat()
        else:
            lease_expires_at = self.lease_expires_at

        created_at = self.created_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "idempotency_key": idempotency_key,
                "status": status,
                "target": target,
                "payload": payload,
                "result": result,
                "attempt": attempt,
                "last_error": last_error,
                "lease_expires_at": lease_expires_at,
                "created_at": created_at,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.side_effect_schema_payload import SideEffectSchemaPayload
        from ..models.side_effect_schema_result_type_0 import SideEffectSchemaResultType0

        d = dict(src_dict)
        id = UUID(d.pop("id"))

        idempotency_key = d.pop("idempotency_key")

        status = d.pop("status")

        target = d.pop("target")

        payload = SideEffectSchemaPayload.from_dict(d.pop("payload"))

        def _parse_result(data: object) -> None | SideEffectSchemaResultType0:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                result_type_0 = SideEffectSchemaResultType0.from_dict(data)

                return result_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SideEffectSchemaResultType0, data)

        result = _parse_result(d.pop("result"))

        attempt = d.pop("attempt")

        def _parse_last_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_error = _parse_last_error(d.pop("last_error"))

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

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        side_effect_schema = cls(
            id=id,
            idempotency_key=idempotency_key,
            status=status,
            target=target,
            payload=payload,
            result=result,
            attempt=attempt,
            last_error=last_error,
            lease_expires_at=lease_expires_at,
            created_at=created_at,
        )

        side_effect_schema.additional_properties = d
        return side_effect_schema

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
