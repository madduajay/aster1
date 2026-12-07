"""Cognee-style schema alignment, with Aster's grounded additive evolution retained."""
from pydantic import BaseModel, ConfigDict, Field, model_validator


class EntityType(BaseModel):
    model_config = ConfigDict(extra='forbid')
    description: str
    properties: dict[str,str] = Field(default_factory=dict)
    parent: str | None = None


class RelationshipType(BaseModel):
    model_config = ConfigDict(extra='forbid')
    subjects: list[str]
    objects: list[str]
    cardinality: str | None = Field(default=None,pattern='^(one|many)$')


class OntologySchema(BaseModel):
    entities: dict[str,EntityType]
    relationships: dict[str,RelationshipType]

    @model_validator(mode='after')
    def references(self):
        for name, entity in self.entities.items():
            if not set(entity.properties.values()).issubset({'string','number','boolean','date'}):raise ValueError('Unsupported ontology property type')
            seen={name}; parent=entity.parent
            while parent:
                if parent not in self.entities or parent in seen: raise ValueError('Invalid ontology hierarchy')
                seen.add(parent); parent=self.entities[parent].parent
        for rule in self.relationships.values():
            if not rule.subjects or not rule.objects or not set(rule.subjects+rule.objects).issubset(self.entities):
                raise ValueError('Unknown ontology relationship type')
        return self


class OntologyManager:
    def __init__(self, repository): self.repository=repository; self._cache=None

    def schema(self):
        import json
        db=self.repository.db
        version=self.repository.store.ontology()['version']
        if self._cache and self._cache['version']==version:
            import copy
            return copy.deepcopy(self._cache)
        with db.connect() as c:
            if not c.execute('SELECT 1 FROM memory_ontology_registry WHERE version=?',(version,)).fetchone():
                from .storage import normalize_ontology
                normalize_ontology(c,c.execute('SELECT * FROM ontology_versions WHERE id=?',(version,)).fetchone())
        entities={r['entity_type']:{'description':r['description'],'properties':json.loads(r['attribute_types']),**({'parent':r['parent_type']} if r['parent_type'] else {})}
                  for r in db.rows('SELECT * FROM memory_ontology_entities WHERE ontology_version=?',(version,))}
        relationships={r['relationship_type']:{'subjects':json.loads(r['allowed_source_types']),'objects':json.loads(r['allowed_target_types']),**({'cardinality':r['cardinality']} if r['cardinality'] else {})}
                       for r in db.rows('SELECT * FROM memory_ontology_relationships WHERE ontology_version=?',(version,))}
        schema={'version':version,'entities':entities,'relationships':relationships}
        OntologySchema.model_validate({k:schema[k] for k in ('entities','relationships')})
        self._cache=schema
        import copy
        return copy.deepcopy(schema)

    def evolve(self,*args,**kwargs):
        self.schema()
        return self.repository.store.evolve(*args,**kwargs)

    def inspect(self):
        import json
        db=self.repository.db
        proposals=db.rows('SELECT * FROM ontology_proposals ORDER BY created DESC LIMIT 20')
        for p in proposals:
            p['changes']=json.loads(p['changes']); p['evidence_ids']=json.loads(p['evidence_ids'])
        return {'namespaces':db.rows('SELECT * FROM memory_ontology_current ORDER BY namespace'),'rules':db.rows('SELECT * FROM memory_ontology_rules WHERE ontology_version=(SELECT MAX(id) FROM ontology_versions)'), 'schema':self.schema(), 'versions':db.rows('SELECT id,parent_id,created,proposal_id FROM ontology_versions ORDER BY id DESC LIMIT 20'), 'proposals':proposals}
