"""Download pinned public model assets. Never executed in a request handler."""
import json
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

MODEL='fastino/gliner2.5-base-v1'
REVISION='07d99c0ba5d15cb3b24e0a236fa99bdd4ef87a5c'
target=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'.runtime/models/gliner2.5-base-v1'
target.mkdir(parents=True,exist_ok=True)
snapshot_download(MODEL,revision=REVISION,local_dir=target,
    allow_patterns=['config.json','encoder_config/config.json','model.safetensors','tokenizer.json','tokenizer_config.json'])
(target/'aster_model.json').write_text(json.dumps({'model':MODEL,'revision':REVISION,'library':'gliner2==2.2.0'}))
print('Prepared',MODEL,REVISION,'at',target)
