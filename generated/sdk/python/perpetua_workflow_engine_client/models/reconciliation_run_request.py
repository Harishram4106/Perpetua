from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.reconciliation_run_request_mode import ReconciliationRunRequestMode
from ..types import UNSET, Unset

T = TypeVar("T", bound="ReconciliationRunRequest")


@_attrs_define
class ReconciliationRunRequest:
    """
    Attributes:
        mode (ReconciliationRunRequestMode | Unset):  Default: ReconciliationRunRequestMode.DIAGNOSE.
        limit (int | Unset):  Default: 100.
        execution_id (None | Unset | UUID):
    """

    mode: ReconciliationRunRequestMode | Unset = ReconciliationRunRequestMode.DIAGNOSE
    limit: int | Unset = 100
    execution_id: None | Unset | UUID = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        mode: str | Unset = UNSET
        if not isinstance(self.mode, Unset):
            mode = self.mode.value

        limit = self.limit

        execution_id: None | str | Unset
        if isinstance(self.execution_id, Unset):
            execution_id = UNSET
        elif isinstance(self.execution_id, UUID):
            execution_id = str(self.execution_id)
        else:
            execution_id = self.execution_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if mode is not UNSET:
            field_dict["mode"] = mode
        if limit is not UNSET:
            field_dict["limit"] = limit
        if execution_id is not UNSET:
            field_dict["execution_id"] = execution_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        _mode = d.pop("mode", UNSET)
        mode: ReconciliationRunRequestMode | Unset
        if isinstance(_mode, Unset):
            mode = UNSET
        else:
            mode = ReconciliationRunRequestMode(_mode)

        limit = d.pop("limit", UNSET)

        def _parse_execution_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                execution_id_type_0 = UUID(data)

                return execution_id_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | Unset | UUID, data)

        execution_id = _parse_execution_id(d.pop("execution_id", UNSET))

        reconciliation_run_request = cls(
            mode=mode,
            limit=limit,
            execution_id=execution_id,
        )

        reconciliation_run_request.additional_properties = d
        return reconciliation_run_request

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
