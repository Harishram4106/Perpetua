from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.start_workflow_request_input import StartWorkflowRequestInput


T = TypeVar("T", bound="StartWorkflowRequest")


@_attrs_define
class StartWorkflowRequest:
    """
    Attributes:
        workflow_type (str | Unset):  Default: 'order_demo'.
        workflow_version (None | str | Unset):
        input_ (StartWorkflowRequestInput | Unset):
        timeout_seconds (int | None | Unset):
        execution_id (None | Unset | UUID):
    """

    workflow_type: str | Unset = "order_demo"
    workflow_version: None | str | Unset = UNSET
    input_: StartWorkflowRequestInput | Unset = UNSET
    timeout_seconds: int | None | Unset = UNSET
    execution_id: None | Unset | UUID = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        workflow_type = self.workflow_type

        workflow_version: None | str | Unset
        if isinstance(self.workflow_version, Unset):
            workflow_version = UNSET
        else:
            workflow_version = self.workflow_version

        input_: dict[str, Any] | Unset = UNSET
        if not isinstance(self.input_, Unset):
            input_ = self.input_.to_dict()

        timeout_seconds: int | None | Unset
        if isinstance(self.timeout_seconds, Unset):
            timeout_seconds = UNSET
        else:
            timeout_seconds = self.timeout_seconds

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
        if workflow_type is not UNSET:
            field_dict["workflow_type"] = workflow_type
        if workflow_version is not UNSET:
            field_dict["workflow_version"] = workflow_version
        if input_ is not UNSET:
            field_dict["input"] = input_
        if timeout_seconds is not UNSET:
            field_dict["timeout_seconds"] = timeout_seconds
        if execution_id is not UNSET:
            field_dict["execution_id"] = execution_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.start_workflow_request_input import StartWorkflowRequestInput

        d = dict(src_dict)
        workflow_type = d.pop("workflow_type", UNSET)

        def _parse_workflow_version(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        workflow_version = _parse_workflow_version(d.pop("workflow_version", UNSET))

        _input_ = d.pop("input", UNSET)
        input_: StartWorkflowRequestInput | Unset
        if isinstance(_input_, Unset):
            input_ = UNSET
        else:
            input_ = StartWorkflowRequestInput.from_dict(_input_)

        def _parse_timeout_seconds(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        timeout_seconds = _parse_timeout_seconds(d.pop("timeout_seconds", UNSET))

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

        start_workflow_request = cls(
            workflow_type=workflow_type,
            workflow_version=workflow_version,
            input_=input_,
            timeout_seconds=timeout_seconds,
            execution_id=execution_id,
        )

        start_workflow_request.additional_properties = d
        return start_workflow_request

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
