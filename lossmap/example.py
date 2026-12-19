"""A deterministic teaching fixture, not an LLM or a replay of the measured pilot."""
def toy_replay():
    """Execute the same three contracts with and without a restored field-name rule."""
    values = [{"name": "B", "id": 2}, {"name": "A", "id": 1}]
    def replay(requirement_present):
        key = "recordId" if requirement_present else "id"
        items = [{key: v["id"], "name": v["name"]} for v in sorted(values, key=lambda x: x["id"])]
        result = {"count": len(items), "items": items}
        tests = {
            "count matches item count": result["count"] == len(values),
            "items sorted by ID": [r[key] for r in items] == [1, 2],
            "external field is recordId": all("recordId" in r and "id" not in r for r in items),
        }
        return {"result": result, "checks": tests, "passed": sum(tests.values()), "total": len(tests)}
    return {"mode": "offline teaching example; no model call",
            "without_rule": replay(False), "with_rule": replay(True)}
