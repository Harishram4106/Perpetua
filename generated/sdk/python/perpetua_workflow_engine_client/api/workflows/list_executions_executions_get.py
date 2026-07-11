from http import HTTPStatus
from typing import Any

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_model import ErrorModel
from ...models.http_validation_error import HTTPValidationError
from ...models.lightweight_execution_summary import LightweightExecutionSummary
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    status: None | str | Unset = UNSET,
    health: None | str | Unset = UNSET,
    active_only: bool | Unset = False,
    terminal_only: bool | Unset = False,
    limit: int | Unset = 50,
    offset: int | Unset = 0,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_status: None | str | Unset
    if isinstance(status, Unset):
        json_status = UNSET
    else:
        json_status = status
    params["status"] = json_status

    json_health: None | str | Unset
    if isinstance(health, Unset):
        json_health = UNSET
    else:
        json_health = health
    params["health"] = json_health

    params["active_only"] = active_only

    params["terminal_only"] = terminal_only

    params["limit"] = limit

    params["offset"] = offset

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/executions",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorModel | HTTPValidationError | list[LightweightExecutionSummary] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = LightweightExecutionSummary.from_dict(response_200_item_data)

            response_200.append(response_200_item)

        return response_200

    if response.status_code == 400:
        response_400 = ErrorModel.from_dict(response.json())

        return response_400

    if response.status_code == 401:
        response_401 = ErrorModel.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = ErrorModel.from_dict(response.json())

        return response_403

    if response.status_code == 404:
        response_404 = ErrorModel.from_dict(response.json())

        return response_404

    if response.status_code == 409:
        response_409 = ErrorModel.from_dict(response.json())

        return response_409

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if response.status_code == 429:
        response_429 = ErrorModel.from_dict(response.json())

        return response_429

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    status: None | str | Unset = UNSET,
    health: None | str | Unset = UNSET,
    active_only: bool | Unset = False,
    terminal_only: bool | Unset = False,
    limit: int | Unset = 50,
    offset: int | Unset = 0,
) -> Response[ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]]:
    """List Executions

     Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see
    their own.

    Args:
        status (None | str | Unset): Filter by exact execution status
        health (None | str | Unset): Filter by derived health bucket
        active_only (bool | Unset): Only non-terminal executions Default: False.
        terminal_only (bool | Unset): Only terminal executions Default: False.
        limit (int | Unset): Max rows to return Default: 50.
        offset (int | Unset): Pagination offset Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]]
    """

    kwargs = _get_kwargs(
        status=status,
        health=health,
        active_only=active_only,
        terminal_only=terminal_only,
        limit=limit,
        offset=offset,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    status: None | str | Unset = UNSET,
    health: None | str | Unset = UNSET,
    active_only: bool | Unset = False,
    terminal_only: bool | Unset = False,
    limit: int | Unset = 50,
    offset: int | Unset = 0,
) -> ErrorModel | HTTPValidationError | list[LightweightExecutionSummary] | None:
    """List Executions

     Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see
    their own.

    Args:
        status (None | str | Unset): Filter by exact execution status
        health (None | str | Unset): Filter by derived health bucket
        active_only (bool | Unset): Only non-terminal executions Default: False.
        terminal_only (bool | Unset): Only terminal executions Default: False.
        limit (int | Unset): Max rows to return Default: 50.
        offset (int | Unset): Pagination offset Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]
    """

    return sync_detailed(
        client=client,
        status=status,
        health=health,
        active_only=active_only,
        terminal_only=terminal_only,
        limit=limit,
        offset=offset,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    status: None | str | Unset = UNSET,
    health: None | str | Unset = UNSET,
    active_only: bool | Unset = False,
    terminal_only: bool | Unset = False,
    limit: int | Unset = 50,
    offset: int | Unset = 0,
) -> Response[ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]]:
    """List Executions

     Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see
    their own.

    Args:
        status (None | str | Unset): Filter by exact execution status
        health (None | str | Unset): Filter by derived health bucket
        active_only (bool | Unset): Only non-terminal executions Default: False.
        terminal_only (bool | Unset): Only terminal executions Default: False.
        limit (int | Unset): Max rows to return Default: 50.
        offset (int | Unset): Pagination offset Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]]
    """

    kwargs = _get_kwargs(
        status=status,
        health=health,
        active_only=active_only,
        terminal_only=terminal_only,
        limit=limit,
        offset=offset,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    status: None | str | Unset = UNSET,
    health: None | str | Unset = UNSET,
    active_only: bool | Unset = False,
    terminal_only: bool | Unset = False,
    limit: int | Unset = 50,
    offset: int | Unset = 0,
) -> ErrorModel | HTTPValidationError | list[LightweightExecutionSummary] | None:
    """List Executions

     Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see
    their own.

    Args:
        status (None | str | Unset): Filter by exact execution status
        health (None | str | Unset): Filter by derived health bucket
        active_only (bool | Unset): Only non-terminal executions Default: False.
        terminal_only (bool | Unset): Only terminal executions Default: False.
        limit (int | Unset): Max rows to return Default: 50.
        offset (int | Unset): Pagination offset Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorModel | HTTPValidationError | list[LightweightExecutionSummary]
    """

    return (
        await asyncio_detailed(
            client=client,
            status=status,
            health=health,
            active_only=active_only,
            terminal_only=terminal_only,
            limit=limit,
            offset=offset,
        )
    ).parsed
