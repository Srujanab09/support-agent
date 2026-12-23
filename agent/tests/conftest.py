from types import SimpleNamespace

import pytest

import graph as g


class FakeModel:
    def __init__(self, reply):
        self.reply = reply

    async def ainvoke(self, prompt):
        return SimpleNamespace(content=self.reply)


class FakeEmbedder:
    async def aembed_query(self, text):
        return [0.0, 0.0, 0.0]


class FakeQdrant:
    def query_points(self, collection, query, limit):
        return SimpleNamespace(points=[SimpleNamespace(score=0.8, payload={'id': 'DSC-101', 'text': 'reboot fix'})])


class FakeTool:
    def __init__(self, name):
        self.name = name

    async def ainvoke(self, args):
        return f'{self.name} ok {args}'


class FakeMCP:
    async def get_tools(self):
        return [FakeTool('get_device'), FakeTool('search_tickets')]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "device"}'))
    monkeypatch.setattr(g, 'llm', FakeModel('Roll back the firmware [DSC-101].'))
    monkeypatch.setattr(g, 'embedder', FakeEmbedder())
    monkeypatch.setattr(g, 'qdrant', FakeQdrant())
    monkeypatch.setattr(g, 'mcp', FakeMCP())
