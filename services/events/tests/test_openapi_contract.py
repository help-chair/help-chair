from pathlib import Path

import pytest
import yaml
from drf_spectacular.generators import SchemaGenerator
from openapi_spec_validator import validate

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
EVENTS_OPENAPI = CONTRACTS / "events" / "openapi.yaml"


@pytest.fixture(scope="module")
def contract_schema():
    return yaml.safe_load(EVENTS_OPENAPI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def generated_schema():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate(schema)
    return schema


def _resolved_contract_schema(schema, node):
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        return _resolved_contract_schema(schema, schema["components"]["schemas"][name])

    if "allOf" in node:
        merged = {"required": [], "properties": {}}
        for part in node["allOf"]:
            resolved = _resolved_contract_schema(schema, part)
            merged["required"].extend(resolved.get("required", []))
            merged["properties"].update(resolved.get("properties", {}))
        for key, value in node.items():
            if key not in ("allOf", "required", "properties"):
                merged[key] = value
        merged["required"] = list(dict.fromkeys(merged["required"]))
        return merged

    return node


def _schema_traits(schema, node):
    if "oneOf" in node:
        nullable = node.get("nullable", False)
        enum = None
        traits = {"type": None, "format": None, "nullable": nullable}
        for branch in node["oneOf"]:
            resolved = _schema_traits(schema, branch)
            if resolved["nullable"] or resolved["type"] is None:
                nullable = True
                continue
            traits.update(
                {
                    "type": resolved["type"],
                    "format": resolved["format"],
                    "enum": resolved["enum"],
                }
            )
        traits["nullable"] = nullable
        return traits

    node = _resolved_contract_schema(schema, node)
    nullable = bool(node.get("nullable", False))
    enum = node.get("enum")
    if enum is not None:
        nullable = nullable or None in enum
        enum = [value for value in enum if value is not None]
    return {
        "type": node.get("type") or ("string" if enum is not None else None),
        "format": node.get("format"),
        "nullable": nullable,
        "enum": enum,
    }


def test_generated_schema_is_valid(generated_schema):
    validate(generated_schema)


def test_generated_schema_matches_v1_1_contract(generated_schema, contract_schema):
    assert generated_schema["info"]["version"] == contract_schema["info"]["version"] == "1.2.0"
    assert generated_schema["servers"] == contract_schema["servers"]
    assert set(generated_schema["paths"]) == set(contract_schema["paths"])
    assert (
        generated_schema["components"]["securitySchemes"]
        == contract_schema["components"]["securitySchemes"]
    )

    security_by_operation = {
        ("/events", "get"): [],
        ("/events", "post"): [{"bearerAuth": []}, {}],
        ("/events/{id}", "get"): [],
        ("/events/{id}", "patch"): [{"bearerAuth": []}],
        ("/events/{id}/history", "get"): [],
        ("/events/{id}/transitions", "get"): [],
        ("/events/{id}/transitions", "post"): [{"bearerAuth": []}],
        ("/events/notifications", "get"): [{"bearerAuth": []}],
        ("/events/notifications/{id}", "patch"): [{"bearerAuth": []}],
        ("/services", "get"): [{"bearerAuth": []}],
        ("/services", "post"): [{"bearerAuth": []}],
        ("/services/{id}", "get"): [{"bearerAuth": []}],
        ("/services/{id}", "put"): [{"bearerAuth": []}],
        ("/services/{id}", "patch"): [{"bearerAuth": []}],
        ("/services/{id}", "delete"): [{"bearerAuth": []}],
        ("/priority-matrix", "get"): [{"bearerAuth": []}],
        ("/priority-matrix/{impact}/{urgency}", "put"): [{"bearerAuth": []}],
        ("/sla-policies", "get"): [{"bearerAuth": []}],
        ("/sla-policies", "post"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "get"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "patch"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "delete"): [{"bearerAuth": []}],
        ("/recurrence-policies", "get"): [{"bearerAuth": []}],
        ("/recurrence-policies", "post"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "get"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "patch"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "delete"): [{"bearerAuth": []}],
    }
    for (path, method), expected in security_by_operation.items():
        assert generated_schema["paths"][path][method]["security"] == expected
        assert contract_schema["paths"][path][method]["security"] == expected


def test_issue_paths_and_operation_ids(generated_schema, contract_schema):
    generated_paths = generated_schema["paths"]
    contract_paths = contract_schema["paths"]

    for path, methods in (
        ("/events", {"get", "post"}),
        ("/events/{id}", {"get"}),
        ("/events/{id}/transitions", {"post"}),
        ("/events/notifications", {"get"}),
        ("/events/notifications/{id}", {"patch"}),
        ("/services", {"get", "post"}),
        ("/services/{id}", {"get", "put", "patch", "delete"}),
        ("/priority-matrix", {"get"}),
        ("/priority-matrix/{impact}/{urgency}", {"put"}),
    ):
        assert path in generated_paths
        assert path in contract_paths
        for method in methods:
            assert method in generated_paths[path]
            assert method in contract_paths[path]

    assert generated_paths["/events"]["get"]["operationId"] == "listEvents"
    assert generated_paths["/events"]["post"]["operationId"] == "registerEvent"
    assert generated_paths["/events/{id}"]["get"]["operationId"] == "getEvent"
    assert generated_paths["/events/{id}/transitions"]["post"]["operationId"] == "transitionEvent"
    assert (
        generated_paths["/events/notifications"]["get"]["operationId"] == "listEventNotifications"
    )
    assert (
        generated_paths["/events/notifications/{id}"]["patch"]["operationId"]
        == "markEventNotificationRead"
    )
    assert generated_paths["/services"]["get"]["operationId"] == "listBusinessServices"
    assert generated_paths["/services"]["post"]["operationId"] == "createBusinessService"
    assert generated_paths["/services/{id}"]["get"]["operationId"] == "getBusinessService"
    assert generated_paths["/services/{id}"]["put"]["operationId"] == "replaceBusinessService"
    assert generated_paths["/services/{id}"]["patch"]["operationId"] == "updateBusinessService"
    assert generated_paths["/services/{id}"]["delete"]["operationId"] == "deleteBusinessService"
    assert generated_paths["/priority-matrix"]["get"]["operationId"] == "listPriorityMatrix"
    assert (
        generated_paths["/priority-matrix/{impact}/{urgency}"]["put"]["operationId"]
        == "updatePriorityMatrixCell"
    )


def test_list_query_parameters(generated_schema):
    parameters = generated_schema["paths"]["/events"]["get"].get("parameters", [])
    names = {parameter["name"] for parameter in parameters if parameter["in"] == "query"}
    expected = {
        "state",
        "event_type",
        "category",
        "priority",
        "origin",
        "service_code",
        "assigned_to_ref",
        "open",
        "created_from",
        "created_to",
        "search",
        "ordering",
        "limit",
        "offset",
    }
    assert names == expected


def test_list_query_constraints_match_view_validation(generated_schema):
    parameters = {
        parameter["name"]: parameter["schema"]
        for parameter in generated_schema["paths"]["/events"]["get"]["parameters"]
        if parameter["in"] == "query"
    }

    assert parameters["created_from"]["format"] == "date-time"
    assert parameters["created_to"]["format"] == "date-time"
    assert parameters["search"]["maxLength"] == 100
    assert parameters["limit"]["minimum"] == 1
    assert parameters["limit"]["maximum"] == 200
    assert parameters["offset"]["minimum"] == 0
    assert set(parameters["ordering"]["enum"]) == {
        "created_at",
        "-created_at",
        "last_seen_at",
        "-last_seen_at",
        "priority",
        "-priority",
        "resolution_due_at",
        "-resolution_due_at",
    }


@pytest.mark.parametrize(
    ("path", "method", "expected_codes"),
    [
        ("/events", "get", {"200", "422"}),
        ("/events", "post", {"200", "201", "422"}),
        ("/events", "post", {"401"}),
        ("/events/{id}", "get", {"200", "404"}),
        ("/events/{id}", "patch", {"200", "401", "403"}),
        ("/events/{id}/transitions", "post", {"200", "401", "403"}),
        ("/events/notifications", "get", {"200", "401"}),
        ("/events/notifications/{id}", "patch", {"200", "401", "404"}),
        ("/events/{id}/kb-survey", "post", {"200", "401", "403", "404", "409", "422"}),
        ("/services", "get", {"200", "401"}),
        ("/services", "post", {"201", "401", "403", "409", "422"}),
        ("/services/{id}", "get", {"200", "401", "404"}),
        ("/services/{id}", "put", {"200", "401", "403", "404", "422"}),
        ("/services/{id}", "patch", {"200", "401", "403", "404", "422"}),
        ("/services/{id}", "delete", {"204", "401", "403", "404", "409"}),
        ("/priority-matrix", "get", {"200", "401"}),
        ("/priority-matrix/{impact}/{urgency}", "put", {"200", "401", "403", "422"}),
        ("/sla-policies", "post", {"201", "401", "403", "409", "422"}),
        ("/sla-policies/{id}", "delete", {"204", "401", "403", "404", "409"}),
        ("/recurrence-policies", "post", {"201", "401", "403", "409", "422"}),
    ],
)
def test_issue_response_codes(generated_schema, path, method, expected_codes):
    responses = set(generated_schema["paths"][path][method]["responses"])
    assert expected_codes <= responses


def test_standard_error_responses_match_contract(generated_schema, contract_schema):
    standard_errors = {
        "400": "BadRequest",
        "405": "MethodNotAllowed",
        "413": "PayloadTooLarge",
        "415": "UnsupportedMediaType",
    }

    for path, path_item in generated_schema["paths"].items():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            expected_codes = {"405"}
            if method in {"post", "put", "patch"}:
                expected_codes.update({"400", "413", "415"})
                assert operation["x-maxRequestBodyBytes"] == 262144
                assert contract_schema["paths"][path][method]["x-maxRequestBodyBytes"] == 262144

            contract_operation = contract_schema["paths"][path][method]
            for code in expected_codes:
                response_ref = f"#/components/responses/{standard_errors[code]}"
                assert operation["responses"][code]["$ref"] == response_ref
                assert contract_operation["responses"][code]["$ref"] == response_ref

    for name in standard_errors.values():
        for schema in (generated_schema, contract_schema):
            error_schema = schema["components"]["responses"][name]["content"]["application/json"][
                "schema"
            ]
            assert error_schema["$ref"] == "#/components/schemas/Error"


def test_event_create_limits_match_contract(generated_schema, contract_schema):
    generated = generated_schema["components"]["schemas"]["EventCreate"]["properties"]
    contract = contract_schema["components"]["schemas"]["EventCreate"]["properties"]

    assert generated["message"]["maxLength"] == contract["message"]["maxLength"] == 10000
    for payload in (generated["payload"], contract["payload"]):
        assert payload["x-maxSerializedBytes"] == 65536
        assert "65536 bytes" in payload["description"]


@pytest.mark.parametrize(
    "component",
    ["EventCreate", "EventRead", "EventListItem", "EventDetail", "EventPage", "Error"],
)
def test_component_properties_and_required(generated_schema, contract_schema, component):
    generated = generated_schema["components"]["schemas"][component]

    contract_node = contract_schema["components"]["schemas"][component]
    contract = _resolved_contract_schema(contract_schema, contract_node)

    assert set(generated.get("properties", {})) == set(contract.get("properties", {})), component
    assert set(generated.get("required", [])) == set(contract.get("required", [])), component


@pytest.mark.parametrize(
    ("component", "fields"),
    [
        ("EventCreate", ["origin", "title", "message"]),
        ("EventRead", ["service_code", "source_name", "impact", "urgency", "priority"]),
        ("EventListItem", ["priority", "service_code", "destination", "assigned_to_ref"]),
        ("EventDetail", ["routing", "service"]),
        ("EventPage", ["count", "next", "previous", "results"]),
        ("Error", ["code", "detail", "fields"]),
    ],
)
def test_component_scalar_types_and_nulllability(
    generated_schema,
    contract_schema,
    component,
    fields,
):
    contract_node = contract_schema["components"]["schemas"][component]
    contract = _resolved_contract_schema(contract_schema, contract_node)
    generated = generated_schema["components"]["schemas"][component]

    for field in fields:
        if field not in contract["properties"] or field not in generated["properties"]:
            continue
        contract_traits = _schema_traits(contract_schema, contract["properties"][field])
        generated_traits = _schema_traits(generated_schema, generated["properties"][field])

        if contract_traits["type"]:
            assert generated_traits["type"] == contract_traits["type"], (component, field)
        if contract_traits["format"]:
            assert generated_traits["format"] == contract_traits["format"], (component, field)
        assert generated_traits["nullable"] == contract_traits["nullable"], (component, field)


def test_priority_matrix_contract_guarantees_nine_cells(generated_schema, contract_schema):
    for schema in (generated_schema, contract_schema):
        items = schema["components"]["schemas"]["PriorityMatrixPage"]["properties"]["items"]
        assert items["minItems"] == 9
        assert items["maxItems"] == 9

    update = generated_schema["paths"]["/priority-matrix/{impact}/{urgency}"]["put"]
    assert set(update["requestBody"]["content"]) == {"application/json"}
    create_service = generated_schema["paths"]["/services"]["post"]
    assert set(create_service["requestBody"]["content"]) == {"application/json"}
