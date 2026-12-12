from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from surge import service

router = APIRouter(prefix="/api/surge", tags=["Surge simulator"])


@router.get("/status")
def surge_status():
    return service.status()


@router.get("/routes")
def surge_routes():
    return service.routes()


@router.post("/refresh", status_code=202)
def surge_refresh(background_tasks: BackgroundTasks):
    if service.status()["running"]:
        return {"status": "already_refreshing"}
    background_tasks.add_task(service.refresh)
    return {"status": "refreshing"}


@router.get("/{origin}/{dest}")
def surge_route(origin: str, dest: str, departure: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
    try:
        return service.route_view(origin, dest, departure)
    except KeyError as error:
        raise HTTPException(404, str(error)) from error
    except LookupError as error:
        raise HTTPException(503, "Surge forecasts are still being computed; try again shortly.") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
