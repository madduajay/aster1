"""Evidence-gated temporal NetworkX graph; persisted identities remain authoritative."""
import networkx as nx


class GraphEngine:
    def __init__(self, repository): self.repository = repository

    def save_edge(self,*args,**kwargs):
        return self.repository.store.save_edge(*args,**kwargs)

    def build(self, user, note_ids, entity_scope=None):
        graph = nx.MultiDiGraph()
        for edge in self.repository.graph_rows(user, note_ids):
            if entity_scope and not entity_scope.edge_matches(edge):continue
            graph.add_node(edge['subject_id'], label=edge['subject'], entity_type=edge['subject_type'])
            graph.add_node(edge['object_id'], label=edge['object'], entity_type=edge['object_type'])
            graph.add_edge(edge['subject_id'], edge['object_id'], key=edge['id'], **edge)
        return graph

    def traverse(self, user, note_ids, query='', limit=12,*,entity_scope=None):
        graph = self.build(user, note_ids,entity_scope)
        # Directed edges retain semantics; undirected view permits bounded neighborhood lookup.
        terms = set(query.casefold().split())
        seeds = [n for n,d in graph.nodes(data=True) if terms & set(d['label'].casefold().split())]
        allowed = set(graph.nodes) if not seeds else set(seeds)
        for seed in seeds[:8]: allowed.update(nx.single_source_shortest_path_length(graph.to_undirected(as_view=True),seed,cutoff=2))
        eligible=[d for a,b,d in graph.edges(data=True) if a in allowed and b in allowed]
        positions={nid:i for i,nid in enumerate(note_ids)}
        # The caller's selected/ranked notes are stronger than insertion order.
        # Importing many later historical edges must not crowd out cuisine or
        # hotel links supported by the highest-priority current evidence.
        eligible.sort(key=lambda e:(min(positions[nid] for nid in e['note_ids']),
            -len(terms & set((e['subject']+' '+e['relationship']+' '+e['object']).casefold().split())),e['id']))
        result=[{k:d[k] for k in ('id','subject','relationship','object','confidence','valid_from','note_ids')} for d in eligible[:limit]]
        from .diagnostics import collector
        sink=collector.get()
        if sink is not None:
            returned={e['id'] for e in result};in_neighborhood={e['id'] for e in eligible}
            sink.setdefault('graph_traversals',[]).append({'supporting_note_ids':list(note_ids),'seed_ids':seeds,'hop_limit':2,'result_limit':limit,
                'returned_edge_ids':[e['id'] for e in result],'excluded_edges':[{'id':d['id'],'reason':'result_limit' if d['id'] in in_neighborhood else 'outside_seed_neighborhood'} for _,_,d in graph.edges(data=True) if d['id'] not in returned]})
        return result
