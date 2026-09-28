from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.auth.roles import Role
from app.main import app

OPEN_PATHS = {
    "/health",
    "/api/auth/login",
    "/api/auth/mfa/enroll",
    "/api/auth/mfa",
    "/api/auth/password",
    "/api/auth/logout",
    "/api/auth/me",
}


def api_routes() -> list[RouteContext]:
    # This FastAPI version keeps included routers as one entry each in
    # app.routes; the route contexts carry the prefixed path and dependencies.
    return [route for route in iter_route_contexts(app.routes) if isinstance(route.original_route, APIRoute)]


def required_role(route: RouteContext) -> Role | None:
    pending = list(route.dependant.dependencies)
    while pending:
        dependant = pending.pop()
        role = getattr(dependant.call, "required_role", None)
        if role is not None:
            return role
        pending.extend(dependant.dependencies)
    return None


def protected_endpoints() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in api_routes()
        if required_role(route) is not None
        for method in route.methods
    }
