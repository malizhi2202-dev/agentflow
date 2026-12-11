"""Submit a real question to the hosted API without reading or printing credentials."""
import json
import urllib.request


def main():
    question = "请分析一个小团队如何评估是否投入新功能，并给出可执行的判断方法。"
    request = urllib.request.Request(
        "http://127.0.0.1:8208/api/ask",
        data=json.dumps({"question": question}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        payload = json.loads(response.read())
        assert response.status == 200
    agents = payload.get("agents") or []
    roles = [agent.get("role") for agent in agents]
    assert len(agents) >= 2 and len(set(roles)) >= 2, roles
    assert all(isinstance(agent.get("analysis"), str) and agent["analysis"].strip() for agent in agents)
    assert isinstance(payload.get("answer"), str) and payload["answer"].strip()
    print(json.dumps({
        "status": "PASS",
        "question": payload.get("question"),
        "roles": roles,
        "analysis_lengths": [len(agent["analysis"]) for agent in agents],
        "answer_length": len(payload["answer"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
