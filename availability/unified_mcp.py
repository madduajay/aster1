"""Unified Dining and Travel MCP service. Discovery never uses web search."""
from contextlib import asynccontextmanager
from pathlib import Path
from inspect import Signature,Parameter
from .tool_schemas import parameter_model

from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP,Context

from .capabilities import CAPABILITIES
from .local_tools import LocalTools
from .security import Security

PORT=55475


def create_app(runtime=None,providers=None):
    from personal_agent import config
    runtime=Path(runtime or config.RUNTIME);security=Security(runtime)
    providers=providers or LocalTools(runtime)
    mcp=FastMCP('Aster Dining and Travel',stateless_http=True,json_response=True,streamable_http_path='/')

    def implementation(name):
        model=parameter_model(name)
        async def invoke(ctx:Context,**arguments)->dict:
            request=ctx.request_context.request
            user=request.headers.get('x-aster-user','') if request is not None else ''
            if not user:return {'status':'denied','message':'An authenticated user scope is required.','records':[]}
            approval=arguments.pop('approval',None)
            parameters=model.model_validate(arguments).model_dump(exclude_none=True)
            return await providers.call(name,parameters,user,approval)
        # FastMCP consumes this normal typed Python signature. Each named tool
        # advertises its own fields; there is no generic parameters envelope.
        fields=[Parameter('ctx',Parameter.KEYWORD_ONLY,annotation=Context)]
        for key,field in model.model_fields.items():
            fields.append(Parameter(key,Parameter.KEYWORD_ONLY,annotation=field.annotation,
                default=Parameter.empty if field.is_required() else None))
        fields.append(Parameter('approval',Parameter.KEYWORD_ONLY,annotation=dict|None,default=None))
        invoke.__signature__=Signature(fields,return_annotation=dict)
        invoke.__annotations__={p.name:p.annotation for p in fields}|{'return':dict}
        return invoke
    for name,capability in CAPABILITIES.items():
        mcp.add_tool(implementation(name),name=name,description=capability.description)
    @mcp.tool()
    def list_capabilities()->dict:
        """List the tool registry, required arguments and configured provider coverage."""
        return {'tools':providers.capabilities(),'web_search':False}
    @asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run():yield
    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    @app.middleware('http')
    async def auth(request:Request,call_next):
        if request.url.path!='/health' and (not security.authorize(request.headers) or not request.headers.get('x-aster-user')):
            return JSONResponse({'detail':'Unauthorized'},401)
        return await call_next(request)
    @app.get('/health')
    def health():return {'service':'dining-travel-mcp','ready':True,'web_search':False,
        'tools':len(CAPABILITIES),'configured_tools':sum(t['configured'] for t in providers.capabilities()),
        'catalog':providers.catalog.coverage()}
    app.mount('/mcp',mcp.streamable_http_app());app.state.providers=providers
    return app


if __name__=='__main__':
    import uvicorn
    uvicorn.run(create_app(),host='127.0.0.1',port=PORT,access_log=False,log_level='warning')
