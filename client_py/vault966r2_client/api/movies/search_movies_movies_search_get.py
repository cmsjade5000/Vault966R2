from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.movie_search_response import MovieSearchResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    q: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    order_by: None | str | Unset = "title_asc",
    page: int | Unset = 1,
    page_size: int | Unset = 24,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_q: None | str | Unset
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    json_year_min: None | str | Unset
    if isinstance(year_min, Unset):
        json_year_min = UNSET
    else:
        json_year_min = year_min
    params["year_min"] = json_year_min

    json_year_max: None | str | Unset
    if isinstance(year_max, Unset):
        json_year_max = UNSET
    else:
        json_year_max = year_max
    params["year_max"] = json_year_max

    json_runtime_min: None | str | Unset
    if isinstance(runtime_min, Unset):
        json_runtime_min = UNSET
    else:
        json_runtime_min = runtime_min
    params["runtime_min"] = json_runtime_min

    json_runtime_max: None | str | Unset
    if isinstance(runtime_max, Unset):
        json_runtime_max = UNSET
    else:
        json_runtime_max = runtime_max
    params["runtime_max"] = json_runtime_max

    json_genres: None | str | Unset
    if isinstance(genres, Unset):
        json_genres = UNSET
    else:
        json_genres = genres
    params["genres"] = json_genres

    json_moods: None | str | Unset
    if isinstance(moods, Unset):
        json_moods = UNSET
    else:
        json_moods = moods
    params["moods"] = json_moods

    json_order_by: None | str | Unset
    if isinstance(order_by, Unset):
        json_order_by = UNSET
    else:
        json_order_by = order_by
    params["order_by"] = json_order_by

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/movies/search",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> ErrorResponse | MovieSearchResponse | None:
    if response.status_code == 200:
        response_200 = MovieSearchResponse.from_dict(response.json())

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

    if response.status_code == 422:
        response_422 = ErrorResponse.from_dict(response.json())

        return response_422

    if response.status_code == 429:
        response_429 = ErrorResponse.from_dict(response.json())

        return response_429

    if response.status_code == 500:
        response_500 = ErrorResponse.from_dict(response.json())

        return response_500

    if response.status_code == 502:
        response_502 = ErrorResponse.from_dict(response.json())

        return response_502

    if response.status_code == 503:
        response_503 = ErrorResponse.from_dict(response.json())

        return response_503

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[ErrorResponse | MovieSearchResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    order_by: None | str | Unset = "title_asc",
    page: int | Unset = 1,
    page_size: int | Unset = 24,
) -> Response[ErrorResponse | MovieSearchResponse]:
    """Search Movies

    Args:
        q (None | str | Unset): Case-insensitive search on movie title
        year_min (None | str | Unset): Earliest release year to include
        year_max (None | str | Unset): Latest release year to include
        runtime_min (None | str | Unset): Minimum runtime in minutes
        runtime_max (None | str | Unset): Maximum runtime in minutes
        genres (None | str | Unset): Comma separated list of genre names
        moods (None | str | Unset): Comma separated list of mood names
        order_by (None | str | Unset):  Default: 'title_asc'.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 24.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MovieSearchResponse]
    """

    kwargs = _get_kwargs(
        q=q,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        genres=genres,
        moods=moods,
        order_by=order_by,
        page=page,
        page_size=page_size,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    order_by: None | str | Unset = "title_asc",
    page: int | Unset = 1,
    page_size: int | Unset = 24,
) -> ErrorResponse | MovieSearchResponse | None:
    """Search Movies

    Args:
        q (None | str | Unset): Case-insensitive search on movie title
        year_min (None | str | Unset): Earliest release year to include
        year_max (None | str | Unset): Latest release year to include
        runtime_min (None | str | Unset): Minimum runtime in minutes
        runtime_max (None | str | Unset): Maximum runtime in minutes
        genres (None | str | Unset): Comma separated list of genre names
        moods (None | str | Unset): Comma separated list of mood names
        order_by (None | str | Unset):  Default: 'title_asc'.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 24.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MovieSearchResponse
    """

    return sync_detailed(
        client=client,
        q=q,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        genres=genres,
        moods=moods,
        order_by=order_by,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    order_by: None | str | Unset = "title_asc",
    page: int | Unset = 1,
    page_size: int | Unset = 24,
) -> Response[ErrorResponse | MovieSearchResponse]:
    """Search Movies

    Args:
        q (None | str | Unset): Case-insensitive search on movie title
        year_min (None | str | Unset): Earliest release year to include
        year_max (None | str | Unset): Latest release year to include
        runtime_min (None | str | Unset): Minimum runtime in minutes
        runtime_max (None | str | Unset): Maximum runtime in minutes
        genres (None | str | Unset): Comma separated list of genre names
        moods (None | str | Unset): Comma separated list of mood names
        order_by (None | str | Unset):  Default: 'title_asc'.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 24.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MovieSearchResponse]
    """

    kwargs = _get_kwargs(
        q=q,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        genres=genres,
        moods=moods,
        order_by=order_by,
        page=page,
        page_size=page_size,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    order_by: None | str | Unset = "title_asc",
    page: int | Unset = 1,
    page_size: int | Unset = 24,
) -> ErrorResponse | MovieSearchResponse | None:
    """Search Movies

    Args:
        q (None | str | Unset): Case-insensitive search on movie title
        year_min (None | str | Unset): Earliest release year to include
        year_max (None | str | Unset): Latest release year to include
        runtime_min (None | str | Unset): Minimum runtime in minutes
        runtime_max (None | str | Unset): Maximum runtime in minutes
        genres (None | str | Unset): Comma separated list of genre names
        moods (None | str | Unset): Comma separated list of mood names
        order_by (None | str | Unset):  Default: 'title_asc'.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 24.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MovieSearchResponse
    """

    return (
        await asyncio_detailed(
            client=client,
            q=q,
            year_min=year_min,
            year_max=year_max,
            runtime_min=runtime_min,
            runtime_max=runtime_max,
            genres=genres,
            moods=moods,
            order_by=order_by,
            page=page,
            page_size=page_size,
        )
    ).parsed
