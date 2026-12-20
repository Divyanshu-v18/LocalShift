"""Static production-source guard; deliberately not an OS network sandbox."""
import ast
from pathlib import Path
import pytest

FORBIDDEN = ('socket', 'urllib', 'requests', 'http.client')
ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ('core', 'platform', 'ui', 'packaging')


def production_sources():
    # An explicit allowlist keeps dependency trees and generated output out of
    # this policy check while still covering every shipped source directory.
    yield from ROOT.glob('*.py')
    for directory in SOURCE_DIRS:
        yield from (ROOT / directory).rglob('*.py')


def forbidden(name):
    return any(name == item or name.startswith(item+'.') for item in FORBIDDEN)


def test_no_network_imports_in_production_package():
    violations=[]
    for path in production_sources():
        if any(p in ('tests', 'fixtures', 'build', 'dist', '__pycache__',
                     '.venv', 'venv', 'env', 'site-packages')
               for p in path.relative_to(ROOT).parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'), filename=str(path))):
            names=[]
            if isinstance(node, ast.Import): names=[alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level==0:
                names=[node.module or '', *((node.module or '')+'.'+alias.name for alias in node.names)]
            elif isinstance(node,ast.Call) and node.args and isinstance(node.args[0],ast.Constant):
                # Literal dynamic import calls, e.g. __import__('socket').
                func=node.func
                if (isinstance(func,ast.Name) and func.id in ('__import__','import_module')) or (isinstance(func,ast.Attribute) and func.attr=='import_module'):
                    if isinstance(node.args[0].value,str): names=[node.args[0].value]
            for name in names:
                if forbidden(name): violations.append(f'{path.relative_to(ROOT)}:{node.lineno}: {name}')
    assert not violations, '\n'.join(violations)
