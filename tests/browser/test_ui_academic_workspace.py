from pathlib import Path
import pytest

@pytest.mark.parametrize("file,marker",[('tasks/index.html', 'academic-filters'), ('tasks/index.html', 'data-importance'), ('tasks/index.html', '<progress'), ('tasks/index.html', 'js/academic_workspace.js'), ('subjects/index.html', 'sw-academic-nav'), ('dependencies/index.html', 'sw-academic-nav'), ('tasks/index.html', 'csrf_token()'), ('dependencies/index.html', 'csrf_token()'), ('tasks/index.html', 'js/tasks.js'), ('subjects/index.html', 'subjects.create')])
def test_academic_template_contract(file, marker):
    assert marker in (Path(__file__).resolve().parents[2]/"app/templates"/file).read_text(encoding="utf-8-sig")
