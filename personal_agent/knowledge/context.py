"""Letta-inspired bounded memory blocks with Hindsight-style evidence selection."""
import json
import hashlib
import os
import tempfile
from pathlib import Path
import tiktoken


class ContextBuilder:
    def __init__(self, budget=4000):
        self.budget=budget
        cache=Path(os.environ.get('TIKTOKEN_CACHE_DIR',os.environ.get('DATA_GYM_CACHE_DIR',str(Path(tempfile.gettempdir())/'data-gym-cache'))))
        key=hashlib.sha1(b'https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken').hexdigest()
        # Never download tokenizer data on a request or during an offline startup.
        self.encoding=tiktoken.get_encoding('cl100k_base') if (cache/key).exists() else None

    def tokens(self, value):
        text=json.dumps(value,ensure_ascii=False,sort_keys=True)
        return len(self.encoding.encode(text,disallowed_special=())) if self.encoding else len(text.encode('utf-8'))

    def build(self, profile, notes, graph, ontology_version, budget=None, selection=None,*,profiles=None):
        budget=self.budget if budget is None else budget
        if not 128<=budget<=16000: raise ValueError('Memory budget must be between 128 and 16000 tokens')
        result={'profile':'','notes':[], 'graph':[], 'dependency_note_ids':[], 'ontology_version':ontology_version,'token_count':16000}
        from .diagnostics import collector,record
        tracing=collector.get() is not None;decisions=[]
        if tracing:record('builder_inputs',{'profile':profile,'profiles':profiles,'notes':notes,'graph':graph,'ontology_version':ontology_version,'budget':budget,'selection_metadata':selection})
        dependencies=set()
        def attempt(field, value, ids, item=None):
            candidate={**result,field:value,'dependency_note_ids':sorted(dependencies|set(ids))}
            size=self.tokens(candidate)
            if tracing:decisions.append({'layer':{'profile':'L3','notes':'L1','graph':'L2'}[field],'id':item,'decision':'excluded' if size>budget else 'included','reason':'token_budget' if size>budget else 'fits_budget','candidate_tokens':size,'budget':budget})
            if size>budget: return False
            result.update(candidate);dependencies.update(ids);return True
        # Whole sentences/records are retained; never truncate an evidence citation.
        for block in profiles if profiles is not None else [profile]:
            if block['text']:attempt('profile','\n\n'.join(filter(None,[result['profile'],block['text']])),block['note_ids'])
        seen=set()
        for note in notes:
            normalized=' '.join(note['text'].casefold().split())
            if normalized in seen:
                if tracing:decisions.append({'layer':'L1','id':note['id'],'decision':'excluded','reason':'duplicate_text'})
                continue
            if attempt('notes',result['notes']+[note],[note['id']],note['id']):seen.add(normalized)
        selected={n['id'] for n in result['notes']}
        for edge in graph:
            if set(edge['note_ids']).issubset(selected):attempt('graph',result['graph']+[edge],edge['note_ids'],edge.get('id'))
            elif tracing:decisions.append({'layer':'L2','id':edge.get('id'),'decision':'excluded','reason':'supporting_notes_not_selected'})
        if selection is not None and self.tokens({**result,'selection':selection})<=budget:
            result['selection']=selection
        result['token_count']=self.tokens(result)
        result['token_count']=self.tokens(result)
        if tracing:
            record('builder_decisions',decisions)
            record('builder_output',result.copy())
        return result

    def combine(self,memories,budget=None):
        """Merge independent selections under ONE budget; keep cited records intact.

        Round-robin notes prevent a busy specific context from consuming all
        space before the broad preference context gets a turn. Rankings remain
        local to each source context; this does not invent a shared fused score.
        """
        from itertools import zip_longest
        profiles=[];seen_profiles=set();graph=[];seen_edges=set();notes=[];seen_notes=set()
        for memory in memories:
            if memory['profile'] and memory['profile'] not in seen_profiles:
                seen_profiles.add(memory['profile'])
                profiles.append({'text':memory['profile'],'note_ids':memory['dependency_note_ids']})
            for edge in memory['graph']:
                ident=edge.get('id') or json.dumps(edge,sort_keys=True)
                if ident not in seen_edges:seen_edges.add(ident);graph.append(edge)
        for group in zip_longest(*(m['notes'] for m in memories)):
            for note in group:
                if note is not None and note['id'] not in seen_notes:
                    seen_notes.add(note['id']);notes.append(note)
        return self.build({'text':'','note_ids':[]},notes,graph,memories[0]['ontology_version'],budget,
            profiles=profiles)
