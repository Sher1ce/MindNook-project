import ast

from scripts.check_architecture import boundary_errors


def test_service_router_imports():
    path = "backend/app/services/materials/papers.py"
    old = "from ...routers.teaching.quizzes import quiz_out"
    assert not boundary_errors(path, ast.parse(old), "service")
    for statement in [old, "import app.routers.x", "from ... import routers",
                      "from backend.app.routers import x as y"]:
        assert boundary_errors(path, ast.parse(old + "\n" + statement), "service")


def test_evidence_writers():
    tree = ast.parse("from app.models import KnowledgeEvidence as KE\nKE()\nm.KnowledgeEvidence()")
    assert len(boundary_errors("backend/app/main.py", tree, "")) == 2
    assert not boundary_errors("backend/app/services/knowledge/knowledge_evidence.py", tree, "service")
    assert not boundary_errors("backend/app/services/review/mistake_migration.py", tree, "migration")
