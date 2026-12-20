"""Prepare pinned data-only Laya assets; request handlers never download models."""
import hashlib,json,sys
from pathlib import Path
from huggingface_hub import snapshot_download

MODEL='convaiinnovations/laya'
REVISION='55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851'
target=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'.runtime/models/laya'
target.mkdir(parents=True,exist_ok=True)
snapshot_download(MODEL,revision=REVISION,local_dir=target,cache_dir=target.parent/'.cache',
    allow_patterns=['rl_agent_config.json','encoder/config.json','model.safetensors','tokenizer/tokenizer.json','tokenizer/tokenizer_config.json'])
files=['rl_agent_config.json','encoder/config.json','model.safetensors','tokenizer/tokenizer.json','tokenizer/tokenizer_config.json']
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for chunk in iter(lambda:f.read(8*1024*1024),b''):h.update(chunk)
 return h.hexdigest()
(target/'aster_model.json').write_text(json.dumps({'model':MODEL,'revision':REVISION,'library':'laya==0.6.0',
    'sha256':{name:digest(target/name) for name in files}},indent=2))
print('Prepared',MODEL,REVISION,'at',target)
