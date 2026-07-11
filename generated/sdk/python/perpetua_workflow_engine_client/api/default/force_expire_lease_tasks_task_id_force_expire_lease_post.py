from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...types import UNSET, Response, Unset


def _get_kwargs(
    task_id: UUID,
    *,
    override: bool | Unset = False,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["override"] = override

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/tasks/{task_id}/force-expire-lease".format(
            task_id=quote(str(task_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Any | HTTPValidationError | None:
    if response.status_code == 200:
        response_200 = response.json()
        return response_200

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[Any | HTTPValidationError]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    task_id: UUID,
    *,
    client: AuthenticatedClient,
    override: bool | Unset = False,
) -> Response[Any | HTTPValidationError]:
    """Force Expire Lease

     Admin action: Force-expire the lease on a task.

    PHASE 6 TIGHTENED SEMANTICS:
    ────────────────────────────
    The action is gated by the execution's current diagnosis.

    Allowed without override:
      - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
      - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)

    Requires ?override=true:
      - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)

    Always rejected:
      - Execution is terminal
      - Task is not in RUNNING status
      - Task has no claimed_by

    Args:
        task_id (UUID):
        override (bool | Unset): If true, force-expire even an active (non-expired) lease. This is
            a dangerous operation and is separately audited. Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        task_id=task_id,
        override=override,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    task_id: UUID,
    *,
    client: AuthenticatedClient,
    override: bool | Unset = False,
) -> Any | HTTPValidationError | None:
    """Force Expire Lease

     Admin action: Force-expire the lease on a task.

    PHASE 6 TIGHTENED SEMANTICS:
    ────────────────────────────
    The action is gated by the execution's current diagnosis.

    Allowed without override:
      - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
      - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)

    Requires ?override=true:
      - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)

    Always rejected:
      - Execution is terminal
      - Task is not in RUNNING status
      - Task has no claimed_by

    Args:
        task_id (UUID):
        override (bool | Unset): If true, force-expire even an active (non-expired) lease. This is
            a dangerous operation and is separately audited. Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | HTTPValidationError
    """

    return sync_detailed(
        task_id=task_id,
        client=client,
        override=override,
    ).parsed


async def asyncio_detailed(
    task_id: UUID,
    *,
    client: AuthenticatedClient,
    override: bool | Unset = False,
) -> Response[Any | HTTPValidationError]:
    """Force Expire Lease

     Admin action: Force-expire the lease on a task.

    PHASE 6 TIGHTENED SEMANTICS:
    ────────────────────────────
    The action is gated by the execution's current diagnosis.

    Allowed without override:
      - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
      - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)

    Requires ?override=true:
      - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)

    Always rejected:
      - Execution is terminal
      - Task is not in RUNNING status
      - Task has no claimed_by

    Args:
        task_id (UUID):
        override (bool | Unset): If true, force-expire even an active (non-expired) lease. This is
            a dangerous operation and is separately audited. Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        task_id=task_id,
        override=override,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    task_id: UUID,
    *,
    client: AuthenticatedClient,
    override: bool | Unset = False,
) -> Any | HTTPValidationError | None:
    """Force Expire Lease

     Admin action: Force-expire the lease on a task.

    PHASE 6 TIGHTENED SEMANTICS:
    ────────────────────────────
    The action is gated by the execution's current diagnosis.

    Allowed without override:
      - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
      - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)

    Requires ?override=true:
      - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)

    Always rejected:
      - Execution is terminal
      - Task is not in RUNNING status
      - Task has no claimed_by

    Args:
        task_id (UUID):
        override (bool | Unset): If true, force-expire even an active (non-expired) lease. This is
            a dangerous operation and is separately audited. Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | HTTPValidationError
    """

    return (
        await asyncio_detailed(
            task_id=task_id,
            client=client,
            override=override,
        )
    ).parsed
