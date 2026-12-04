from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.refresh_recommendation_api_collection_health_recommendation_refresh_post_response_refresh_recommendation_api_collection_health_recommendation_refresh_post import (
    RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost,
)
from ...types import Response


def _get_kwargs() -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/collection-health/recommendation/refresh",
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> (
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
    | None
):
    if response.status_code == 200:
        response_200 = RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost.from_dict(
            response.json()
        )

        return response_200

    if response.status_code == 400:
        response_400 = ErrorResponse.from_dict(response.json())

        return response_400

    if response.status_code == 401:
        response_401 = ErrorResponse.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = ErrorResponse.from_dict(response.json())

        return response_403

    if response.status_code == 404:
        response_404 = ErrorResponse.from_dict(response.json())

        return response_404

    if response.status_code == 429:
        response_429 = ErrorResponse.from_dict(response.json())

        return response_429

    if response.status_code == 500:
        response_500 = ErrorResponse.from_dict(response.json())

        return response_500

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
) -> Response[
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
]:
    """Refresh Recommendation

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost]
    """

    kwargs = _get_kwargs()

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
) -> (
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
    | None
):
    """Refresh Recommendation

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
    """

    return sync_detailed(
        client=client,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
) -> Response[
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
]:
    """Refresh Recommendation

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost]
    """

    kwargs = _get_kwargs()

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
) -> (
    ErrorResponse
    | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
    | None
):
    """Refresh Recommendation

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RefreshRecommendationApiCollectionHealthRecommendationRefreshPostResponseRefreshRecommendationApiCollectionHealthRecommendationRefreshPost
    """

    return (
        await asyncio_detailed(
            client=client,
        )
    ).parsed
