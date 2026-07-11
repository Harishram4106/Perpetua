from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.diagnosis_schema import DiagnosisSchema
    from ..models.event_schema import EventSchema
    from ..models.execution_detail_input import ExecutionDetailInput
    from ..models.execution_detail_patch_decisions import ExecutionDetailPatchDecisions
    from ..models.side_effect_schema import SideEffectSchema
    from ..models.task_schema import TaskSchema
    from ..models.timer_schema import TimerSchema


T = TypeVar("T", bound="ExecutionDetail")


@_attrs_define
class ExecutionDetail:
    """
    Attributes:
        id (UUID):
        workflow_type (str):
        workflow_version (str):
        status (str):
        input_ (ExecutionDetailInput):
        current_seq (int):
        created_at (datetime.datetime):
        updated_at (datetime.datetime):
        events (list[EventSchema]):
        tasks (list[TaskSchema]):
        side_effects (list[SideEffectSchema]):
        deadline_at (datetime.datetime | None | Unset):
        cancel_requested_at (datetime.datetime | None | Unset):
        terminal_reason (None | str | Unset):
        timers (list[TimerSchema] | Unset):
        derived_state (None | str | Unset):
        diagnosis (DiagnosisSchema | None | Unset):
        patch_decisions (ExecutionDetailPatchDecisions | Unset):
        latest_checkpoint_seq (int | Unset):  Default: 0.
        is_replaying_from_checkpoint (bool | Unset):  Default: False.
    """

    id: UUID
    workflow_type: str
    workflow_version: str
    status: str
    input_: ExecutionDetailInput
    current_seq: int
    created_at: datetime.datetime
    updated_at: datetime.datetime
    events: list[EventSchema]
    tasks: list[TaskSchema]
    side_effects: list[SideEffectSchema]
    deadline_at: datetime.datetime | None | Unset = UNSET
    cancel_requested_at: datetime.datetime | None | Unset = UNSET
    terminal_reason: None | str | Unset = UNSET
    timers: list[TimerSchema] | Unset = UNSET
    derived_state: None | str | Unset = UNSET
    diagnosis: DiagnosisSchema | None | Unset = UNSET
    patch_decisions: ExecutionDetailPatchDecisions | Unset = UNSET
    latest_checkpoint_seq: int | Unset = 0
    is_replaying_from_checkpoint: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.diagnosis_schema import DiagnosisSchema

        id = str(self.id)

        workflow_type = self.workflow_type

        workflow_version = self.workflow_version

        status = self.status

        input_ = self.input_.to_dict()

        current_seq = self.current_seq

        created_at = self.created_at.isoformat()

        updated_at = self.updated_at.isoformat()

        events = []
        for events_item_data in self.events:
            events_item = events_item_data.to_dict()
            events.append(events_item)

        tasks = []
        for tasks_item_data in self.tasks:
            tasks_item = tasks_item_data.to_dict()
            tasks.append(tasks_item)

        side_effects = []
        for side_effects_item_data in self.side_effects:
            side_effects_item = side_effects_item_data.to_dict()
            side_effects.append(side_effects_item)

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

        timers: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.timers, Unset):
            timers = []
            for timers_item_data in self.timers:
                timers_item = timers_item_data.to_dict()
                timers.append(timers_item)

        derived_state: None | str | Unset
        if isinstance(self.derived_state, Unset):
            derived_state = UNSET
        else:
            derived_state = self.derived_state

        diagnosis: dict[str, Any] | None | Unset
        if isinstance(self.diagnosis, Unset):
            diagnosis = UNSET
        elif isinstance(self.diagnosis, DiagnosisSchema):
            diagnosis = self.diagnosis.to_dict()
        else:
            diagnosis = self.diagnosis

        patch_decisions: dict[str, Any] | Unset = UNSET
        if not isinstance(self.patch_decisions, Unset):
            patch_decisions = self.patch_decisions.to_dict()

        latest_checkpoint_seq = self.latest_checkpoint_seq

        is_replaying_from_checkpoint = self.is_replaying_from_checkpoint

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "workflow_type": workflow_type,
                "workflow_version": workflow_version,
                "status": status,
                "input": input_,
                "current_seq": current_seq,
                "created_at": created_at,
                "updated_at": updated_at,
                "events": events,
                "tasks": tasks,
                "side_effects": side_effects,
            }
        )
        if deadline_at is not UNSET:
            field_dict["deadline_at"] = deadline_at
        if cancel_requested_at is not UNSET:
            field_dict["cancel_requested_at"] = cancel_requested_at
        if terminal_reason is not UNSET:
            field_dict["terminal_reason"] = terminal_reason
        if timers is not UNSET:
            field_dict["timers"] = timers
        if derived_state is not UNSET:
            field_dict["derived_state"] = derived_state
        if diagnosis is not UNSET:
            field_dict["diagnosis"] = diagnosis
        if patch_decisions is not UNSET:
            field_dict["patch_decisions"] = patch_decisions
        if latest_checkpoint_seq is not UNSET:
            field_dict["latest_checkpoint_seq"] = latest_checkpoint_seq
        if is_replaying_from_checkpoint is not UNSET:
            field_dict["is_replaying_from_checkpoint"] = is_replaying_from_checkpoint

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.diagnosis_schema import DiagnosisSchema
        from ..models.event_schema import EventSchema
        from ..models.execution_detail_input import ExecutionDetailInput
        from ..models.execution_detail_patch_decisions import ExecutionDetailPatchDecisions
        from ..models.side_effect_schema import SideEffectSchema
        from ..models.task_schema import TaskSchema
        from ..models.timer_schema import TimerSchema

        d = dict(src_dict)
        id = UUID(d.pop("id"))

        workflow_type = d.pop("workflow_type")

        workflow_version = d.pop("workflow_version")

        status = d.pop("status")

        input_ = ExecutionDetailInput.from_dict(d.pop("input"))

        current_seq = d.pop("current_seq")

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updated_at"))

        events = []
        _events = d.pop("events")
        for events_item_data in _events:
            events_item = EventSchema.from_dict(events_item_data)

            events.append(events_item)

        tasks = []
        _tasks = d.pop("tasks")
        for tasks_item_data in _tasks:
            tasks_item = TaskSchema.from_dict(tasks_item_data)

            tasks.append(tasks_item)

        side_effects = []
        _side_effects = d.pop("side_effects")
        for side_effects_item_data in _side_effects:
            side_effects_item = SideEffectSchema.from_dict(side_effects_item_data)

            side_effects.append(side_effects_item)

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

        _timers = d.pop("timers", UNSET)
        timers: list[TimerSchema] | Unset = UNSET
        if _timers is not UNSET:
            timers = []
            for timers_item_data in _timers:
                timers_item = TimerSchema.from_dict(timers_item_data)

                timers.append(timers_item)

        def _parse_derived_state(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        derived_state = _parse_derived_state(d.pop("derived_state", UNSET))

        def _parse_diagnosis(data: object) -> DiagnosisSchema | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                diagnosis_type_0 = DiagnosisSchema.from_dict(data)

                return diagnosis_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DiagnosisSchema | None | Unset, data)

        diagnosis = _parse_diagnosis(d.pop("diagnosis", UNSET))

        _patch_decisions = d.pop("patch_decisions", UNSET)
        patch_decisions: ExecutionDetailPatchDecisions | Unset
        if isinstance(_patch_decisions, Unset):
            patch_decisions = UNSET
        else:
            patch_decisions = ExecutionDetailPatchDecisions.from_dict(_patch_decisions)

        latest_checkpoint_seq = d.pop("latest_checkpoint_seq", UNSET)

        is_replaying_from_checkpoint = d.pop("is_replaying_from_checkpoint", UNSET)

        execution_detail = cls(
            id=id,
            workflow_type=workflow_type,
            workflow_version=workflow_version,
            status=status,
            input_=input_,
            current_seq=current_seq,
            created_at=created_at,
            updated_at=updated_at,
            events=events,
            tasks=tasks,
            side_effects=side_effects,
            deadline_at=deadline_at,
            cancel_requested_at=cancel_requested_at,
            terminal_reason=terminal_reason,
            timers=timers,
            derived_state=derived_state,
            diagnosis=diagnosis,
            patch_decisions=patch_decisions,
            latest_checkpoint_seq=latest_checkpoint_seq,
            is_replaying_from_checkpoint=is_replaying_from_checkpoint,
        )

        execution_detail.additional_properties = d
        return execution_detail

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
