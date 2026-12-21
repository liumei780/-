import importlib.util, json
from pathlib import Path
root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('g', root / 'scripts/generate_shop_history.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
root_data = json.loads((root / 'tests/fixtures/request_hash_vectors.json').read_text(encoding='utf-8'))
for v in root_data['vectors']:
    h, p = mod.canonical_request_hash([tuple(x) for x in v['items']])
    assert p == v['payload'] and h == v['sha256'], (p, h)
print('request hash vectors ok:', len(root_data['vectors']))
