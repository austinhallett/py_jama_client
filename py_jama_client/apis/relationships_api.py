"""
Relationships API module

Example usage:

    >>> from py_jama_client.client import JamaClient
    >>> client = JamaClient(host=HOST, credentials=(USERNAME, PASSWORD))
    >>> relationships_api = RelationshipsAPI(client)
    >>> relationships = relationships_api.get_relationships(project_id=82)
"""

import logging
import time

from py_jama_client.apis._include import with_include, with_query
from py_jama_client.apis._path import segment
from py_jama_client.client import JamaClient, bound_retry_after
from py_jama_client.constants import (
    DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE,
    DEFAULT_ALLOWED_RESULTS_PER_PAGE,
    MAX_THROTTLE_WAITS,
)
from py_jama_client.exceptions import (
    APIException,
    CoreException,
    TooManyRequestsException,
)
from py_jama_client.response import ClientResponse

py_jama_client_logger = logging.getLogger("py_jama_client")


class RelationshipsAPI:
    client: JamaClient

    resource_path = "relationships"

    def __init__(self, client: JamaClient):
        self.client = client

    def get_relationships(
        self,
        project_id: int,
        *,
        params: dict | None = None,
        include: list[str] | None = None,
        allowed_results_per_page: int | None = None,
        **kwargs,
    ):
        """
        Returns a list of all relationships of a specified project

        Args:
            include: links to include as full objects in the linked map
            project_id: the api project id of a project
            allowed_results_per_page: number of results per page

        Returns: a list of dictionary objects that represents a relationships

        """
        params = with_include(params, include)
        resource_path = "relationships"

        params = {**(params or {}), "project": project_id}

        # Minimal request to check if lastId is required
        response = self.client.get(
            resource_path,
            params=params | {"maxResults": 1, "omitCount": "true"},
            **kwargs,
        )
        if (
            response.status_code == 400
            and "lastId parameter is now required" in response.text
        ):
            last_id_required = True
        else:
            last_id_required = False

        if last_id_required:
            return self.get_all_lastid(
                resource_path,
                params,
                allowed_results_per_page=(
                    allowed_results_per_page or DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE
                ),
                **kwargs,
            )
        else:
            return self.client.get_all(
                resource_path,
                params,
                allowed_results_per_page=(
                    allowed_results_per_page or DEFAULT_ALLOWED_RESULTS_PER_PAGE
                ),
                **kwargs,
            )

    def get_all_lastid(
        self,
        resource_path: str,
        params: dict | None = None,
        allowed_results_per_page=DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE,
        **kwargs,
    ):
        """
        This method will get all of the resources specified by the resource
        parameter, if an id or some other parameter is required for the
        resource, include it in the params parameter.
        Returns a single JSON array with all of the retrieved items.
        """

        if (
            allowed_results_per_page < 1
            or allowed_results_per_page > DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE
        ):
            raise ValueError(
                "Allowed results per page must be between 1 and "
                f"{DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE}"
            )

        last_id = 0
        throttle_waits = 0
        omit_count = (
            params is not None and str(params.get("omitCount", "")).lower() == "true"
        )

        data, meta, links, linked = [], {}, {}, {}  # type: ignore[var-annotated]
        while True:
            try:
                page = self.get_page_lastid(
                    resource_path,
                    last_id,
                    params=params,
                    allowed_results_per_page=allowed_results_per_page,
                    **kwargs,
                )
            except TooManyRequestsException as err:
                throttle_waits += 1
                if throttle_waits > MAX_THROTTLE_WAITS:
                    raise
                wait = bound_retry_after(err.retry_after)
                py_jama_client_logger.info(f"Throttled (429); waiting {wait:.1f}s")
                time.sleep(wait)
                continue
            throttle_waits = 0

            meta.update(page.meta)
            links.update(page.links)

            for item_type_key, page_items in page.linked.items():
                linked.setdefault(item_type_key, {}).update(page_items)
            if not page.data:
                break
            last_id = page.data[-1]["id"]
            data.extend(page.data)
            total_results = (page.meta.get("pageInfo") or {}).get("totalResults")
            if (
                not omit_count
                and isinstance(total_results, int)
                and total_results > 0
                and len(data) >= total_results
            ):
                break
            if len(page.data) < allowed_results_per_page:
                break

        if omit_count:
            meta.setdefault("pageInfo", {})["totalResults"] = len(data)

        return ClientResponse(meta, links, linked, data)

    def get_page_lastid(
        self,
        resource_path: str,
        last_id: int,
        params: dict | None = None,
        allowed_results_per_page=DEFAULT_ALLOWED_LASTID_RESULTS_PER_PAGE,
        **kwargs,
    ):
        """
        This method will return one page of results from the specified
        resource type.
        Pass any needed parameters along
        The response object will be returned
        """
        pagination = {"lastId": last_id, "maxResults": allowed_results_per_page}

        if params is None:
            params = pagination
        else:
            params = params.copy()
            params.update(pagination)

        try:
            response = self.client.get(resource_path, params=params, **kwargs)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)

    def get_relationship(
        self,
        relationship_id: int,
        *,
        params: dict | None = None,
        include: list[str] | None = None,
        **kwargs,
    ):
        """
        Returns a specific relationship object of a specified relationship ID

        Args:
            include: links to include as full objects in the linked map
            relationship_id: the api project id of a relationship

        Returns: a dictionary object that represents a relationship

        """
        params = with_include(params, include)
        resource_path = f"relationships/{segment(relationship_id)}"
        try:
            response = self.client.get(resource_path, params, **kwargs)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)

    def post_relationship(
        self,
        from_item: int,
        to_item: int,
        relationship_type: int | None = None,
        *,
        params: dict | None = None,
        **kwargs,
    ):
        """
        Args:
            from_item: integer API id of the source item
            to_item: integer API id of the target item
            relationship_type: Optional integer API id of the relationship
                type to create

        Returns: The integer ID of the newly created relationship.

        """
        body = {
            "fromItem": from_item,
            "toItem": to_item,
        }
        if relationship_type is not None:
            body["relationshipType"] = relationship_type
        resource_path = "relationships/"
        try:
            response = self.client.post(
                resource_path,
                params,
                json=body,
                **kwargs,
            )
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)

    def put_relationship(
        self,
        relationship_id: int,
        from_item: int,
        to_item: int,
        relationship_type: int | None = None,
        *,
        params: dict | None = None,
        **kwargs,
    ):
        """
        Args:
            relationship_id: integer API id of the relationship
            from_item: integer API id of the source item
            to_item: integer API id of the target item
            relationship_type: Optional integer API id of the relationship
                type to create
        """
        body = {"fromItem": from_item, "toItem": to_item}
        if relationship_type is not None:
            body["relationshipType"] = relationship_type
        resource_path = f"relationships/{segment(relationship_id)}"
        try:
            response = self.client.put(resource_path, params, json=body, **kwargs)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)

    def delete_relationship(self, relationship_id: int) -> int:
        """
        Deletes a relationship with the specified relationship ID

        Args:
            relationship_id: the api project id of a relationship

        Returns: The success status code.

        """
        resource_path = f"relationships/{segment(relationship_id)}"
        try:
            response = self.client.delete(resource_path)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return response.status_code

    def delete_relationship_suspect(self, relationship_id: int) -> int:
        """
        Removes suspect status of a relationship with the
        specified relationship ID

        Args:
            relationship_id: the api project id of a relationship

        Returns: The success status code.

        """
        resource_path = f"relationships/{segment(relationship_id)}/suspect"
        try:
            response = self.client.delete(resource_path)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return response.status_code

    def get_relationship_rule_sets(self):
        """
        This method will return all relationship rule sets across all projects
        of the Jama Connect instance.

        Returns: An array of dictionary objects representing a rule set and
        its associated rules

        """
        resource_path = "relationshiprulesets/"
        return self.client.get_all(resource_path)

    def get_relationship_rule_set(self, relationship_id: int):
        """
        This method will return the relationship rule sets by id.

        Returns: A dictionary object representing a rule set and its
                 associated rules

        """
        resource_path = f"relationshiprulesets/{segment(relationship_id)}"
        response = self.client.get(resource_path)
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)

    def get_relationship_types(
        self,
        *,
        params: dict | None = None,
        include: list[str] | None = None,
        allowed_results_per_page=DEFAULT_ALLOWED_RESULTS_PER_PAGE,
        **kwargs,
    ):
        """
        This method will return all relationship types of the across all
        projects of the Jama Connect instance.

        Args:
            include: links to include as full objects in the linked map
            allowed_results_per_page: Number of results per page

        Returns: An array of dictionary objects

        """
        params = with_include(params, include)
        resource_path = "relationshiptypes/"
        return self.client.get_all(
            resource_path,
            params,
            allowed_results_per_page=allowed_results_per_page,
            **kwargs,
        )

    def get_relationship_type(
        self,
        relationship_type_id: int,
        *,
        params: dict | None = None,
        include: list[str] | None = None,
        timestamp: str | None = None,
        **kwargs,
    ):
        """
        Gets relationship type information for a specific relationship type id.

        Args:
            include: links to include as full objects in the linked map
            relationship_type_id: The api id of the item type to fetch
            timestamp: get the relationship type at this date and time, in
                ISO8601 format (milliseconds or seconds) -
                "yyyy-MM-dd'T'HH:mm:ss.SSSZ" or "yyyy-MM-dd'T'HH:mm:ssZ"
                (sent as timestamp; overrides the same key in params)

        Returns: JSON object

        """
        params = with_include(params, include)
        params = with_query(params, timestamp=timestamp)
        resource_path = f"relationshiptypes/{segment(relationship_type_id)}"
        try:
            response = self.client.get(resource_path, params, **kwargs)
        except CoreException as err:
            py_jama_client_logger.error(err)
            raise APIException(str(err))
        JamaClient.handle_response_status(response)
        return ClientResponse.from_response(response)
