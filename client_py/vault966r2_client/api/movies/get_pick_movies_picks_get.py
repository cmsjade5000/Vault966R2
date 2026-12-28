from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.movie_read import MovieRead
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    q: None | str | Unset = UNSET,
    mood: None | str | Unset = UNSET,
    genre: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    actor_id: None | str | Unset = UNSET,
    director_id: None | str | Unset = UNSET,
    collection: None | str | Unset = UNSET,
    story_group: None | str | Unset = UNSET,
    owned_4k: bool | Unset = False,
    imdb_min: None | str | Unset = UNSET,
    rt_min: None | str | Unset = UNSET,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_q: None | str | Unset
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    json_mood: None | str | Unset
    if isinstance(mood, Unset):
        json_mood = UNSET
    else:
        json_mood = mood
    params["mood"] = json_mood

    json_genre: None | str | Unset
    if isinstance(genre, Unset):
        json_genre = UNSET
    else:
        json_genre = genre
    params["genre"] = json_genre

    json_moods: None | str | Unset
    if isinstance(moods, Unset):
        json_moods = UNSET
    else:
        json_moods = moods
    params["moods"] = json_moods

    json_genres: None | str | Unset
    if isinstance(genres, Unset):
        json_genres = UNSET
    else:
        json_genres = genres
    params["genres"] = json_genres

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

    json_actor_id: None | str | Unset
    if isinstance(actor_id, Unset):
        json_actor_id = UNSET
    else:
        json_actor_id = actor_id
    params["actor_id"] = json_actor_id

    json_director_id: None | str | Unset
    if isinstance(director_id, Unset):
        json_director_id = UNSET
    else:
        json_director_id = director_id
    params["director_id"] = json_director_id

    json_collection: None | str | Unset
    if isinstance(collection, Unset):
        json_collection = UNSET
    else:
        json_collection = collection
    params["collection"] = json_collection

    json_story_group: None | str | Unset
    if isinstance(story_group, Unset):
        json_story_group = UNSET
    else:
        json_story_group = story_group
    params["story_group"] = json_story_group

    params["owned_4k"] = owned_4k

    json_imdb_min: None | str | Unset
    if isinstance(imdb_min, Unset):
        json_imdb_min = UNSET
    else:
        json_imdb_min = imdb_min
    params["imdb_min"] = json_imdb_min

    json_rt_min: None | str | Unset
    if isinstance(rt_min, Unset):
        json_rt_min = UNSET
    else:
        json_rt_min = rt_min
    params["rt_min"] = json_rt_min

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/movies/picks",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> ErrorResponse | MovieRead | None:
    if response.status_code == 200:
        response_200 = MovieRead.from_dict(response.json())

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
) -> Response[ErrorResponse | MovieRead]:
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
    mood: None | str | Unset = UNSET,
    genre: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    actor_id: None | str | Unset = UNSET,
    director_id: None | str | Unset = UNSET,
    collection: None | str | Unset = UNSET,
    story_group: None | str | Unset = UNSET,
    owned_4k: bool | Unset = False,
    imdb_min: None | str | Unset = UNSET,
    rt_min: None | str | Unset = UNSET,
) -> Response[ErrorResponse | MovieRead]:
    """Get Pick

    Args:
        q (None | str | Unset): Case-insensitive search filter
        mood (None | str | Unset): Desired mood name
        genre (None | str | Unset): Restrict to this genre
        moods (None | str | Unset): Comma separated list of mood names
        genres (None | str | Unset): Comma separated list of genre names
        year_min (None | str | Unset):
        year_max (None | str | Unset):
        runtime_min (None | str | Unset):
        runtime_max (None | str | Unset):
        actor_id (None | str | Unset):
        director_id (None | str | Unset):
        collection (None | str | Unset):
        story_group (None | str | Unset):
        owned_4k (bool | Unset):  Default: False.
        imdb_min (None | str | Unset):
        rt_min (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MovieRead]
    """

    kwargs = _get_kwargs(
        q=q,
        mood=mood,
        genre=genre,
        moods=moods,
        genres=genres,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        actor_id=actor_id,
        director_id=director_id,
        collection=collection,
        story_group=story_group,
        owned_4k=owned_4k,
        imdb_min=imdb_min,
        rt_min=rt_min,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    mood: None | str | Unset = UNSET,
    genre: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    actor_id: None | str | Unset = UNSET,
    director_id: None | str | Unset = UNSET,
    collection: None | str | Unset = UNSET,
    story_group: None | str | Unset = UNSET,
    owned_4k: bool | Unset = False,
    imdb_min: None | str | Unset = UNSET,
    rt_min: None | str | Unset = UNSET,
) -> ErrorResponse | MovieRead | None:
    """Get Pick

    Args:
        q (None | str | Unset): Case-insensitive search filter
        mood (None | str | Unset): Desired mood name
        genre (None | str | Unset): Restrict to this genre
        moods (None | str | Unset): Comma separated list of mood names
        genres (None | str | Unset): Comma separated list of genre names
        year_min (None | str | Unset):
        year_max (None | str | Unset):
        runtime_min (None | str | Unset):
        runtime_max (None | str | Unset):
        actor_id (None | str | Unset):
        director_id (None | str | Unset):
        collection (None | str | Unset):
        story_group (None | str | Unset):
        owned_4k (bool | Unset):  Default: False.
        imdb_min (None | str | Unset):
        rt_min (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MovieRead
    """

    return sync_detailed(
        client=client,
        q=q,
        mood=mood,
        genre=genre,
        moods=moods,
        genres=genres,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        actor_id=actor_id,
        director_id=director_id,
        collection=collection,
        story_group=story_group,
        owned_4k=owned_4k,
        imdb_min=imdb_min,
        rt_min=rt_min,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    mood: None | str | Unset = UNSET,
    genre: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    actor_id: None | str | Unset = UNSET,
    director_id: None | str | Unset = UNSET,
    collection: None | str | Unset = UNSET,
    story_group: None | str | Unset = UNSET,
    owned_4k: bool | Unset = False,
    imdb_min: None | str | Unset = UNSET,
    rt_min: None | str | Unset = UNSET,
) -> Response[ErrorResponse | MovieRead]:
    """Get Pick

    Args:
        q (None | str | Unset): Case-insensitive search filter
        mood (None | str | Unset): Desired mood name
        genre (None | str | Unset): Restrict to this genre
        moods (None | str | Unset): Comma separated list of mood names
        genres (None | str | Unset): Comma separated list of genre names
        year_min (None | str | Unset):
        year_max (None | str | Unset):
        runtime_min (None | str | Unset):
        runtime_max (None | str | Unset):
        actor_id (None | str | Unset):
        director_id (None | str | Unset):
        collection (None | str | Unset):
        story_group (None | str | Unset):
        owned_4k (bool | Unset):  Default: False.
        imdb_min (None | str | Unset):
        rt_min (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MovieRead]
    """

    kwargs = _get_kwargs(
        q=q,
        mood=mood,
        genre=genre,
        moods=moods,
        genres=genres,
        year_min=year_min,
        year_max=year_max,
        runtime_min=runtime_min,
        runtime_max=runtime_max,
        actor_id=actor_id,
        director_id=director_id,
        collection=collection,
        story_group=story_group,
        owned_4k=owned_4k,
        imdb_min=imdb_min,
        rt_min=rt_min,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    q: None | str | Unset = UNSET,
    mood: None | str | Unset = UNSET,
    genre: None | str | Unset = UNSET,
    moods: None | str | Unset = UNSET,
    genres: None | str | Unset = UNSET,
    year_min: None | str | Unset = UNSET,
    year_max: None | str | Unset = UNSET,
    runtime_min: None | str | Unset = UNSET,
    runtime_max: None | str | Unset = UNSET,
    actor_id: None | str | Unset = UNSET,
    director_id: None | str | Unset = UNSET,
    collection: None | str | Unset = UNSET,
    story_group: None | str | Unset = UNSET,
    owned_4k: bool | Unset = False,
    imdb_min: None | str | Unset = UNSET,
    rt_min: None | str | Unset = UNSET,
) -> ErrorResponse | MovieRead | None:
    """Get Pick

    Args:
        q (None | str | Unset): Case-insensitive search filter
        mood (None | str | Unset): Desired mood name
        genre (None | str | Unset): Restrict to this genre
        moods (None | str | Unset): Comma separated list of mood names
        genres (None | str | Unset): Comma separated list of genre names
        year_min (None | str | Unset):
        year_max (None | str | Unset):
        runtime_min (None | str | Unset):
        runtime_max (None | str | Unset):
        actor_id (None | str | Unset):
        director_id (None | str | Unset):
        collection (None | str | Unset):
        story_group (None | str | Unset):
        owned_4k (bool | Unset):  Default: False.
        imdb_min (None | str | Unset):
        rt_min (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MovieRead
    """

    return (
        await asyncio_detailed(
            client=client,
            q=q,
            mood=mood,
            genre=genre,
            moods=moods,
            genres=genres,
            year_min=year_min,
            year_max=year_max,
            runtime_min=runtime_min,
            runtime_max=runtime_max,
            actor_id=actor_id,
            director_id=director_id,
            collection=collection,
            story_group=story_group,
            owned_4k=owned_4k,
            imdb_min=imdb_min,
            rt_min=rt_min,
        )
    ).parsed
