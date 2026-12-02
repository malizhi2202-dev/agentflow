"""Workspace-scoped plugin package publishing and immutable versions."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from database import get_db
from services import plugin_package_publishing as packages
from services import plugin_installations as installations


router = APIRouter(prefix="/api/workspaces", tags=["plugin-packages"])
_MAX_MULTIPART_OVERHEAD = 64 * 1024


def _translate(error: packages.PackageError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


async def _json_object(request: Request, allowed: set[str]) -> dict:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON request body") from exc
    if not isinstance(body, dict) or set(body) - allowed:
        raise HTTPException(status_code=400, detail="request body contains unsupported fields")
    return body


@router.get("/{workspace_id}/plugins/packages")
def list_plugin_packages(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    packages.require_workspace_member(db, workspace_id, request)
    return {"packages": packages.list_packages(db, workspace_id)}


@router.post("/{workspace_id}/plugins/packages", status_code=201)
async def publish_plugin_package(workspace_id: int, request: Request,
                                 db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    content_length = request.headers.get("content-length")
    try:
        body_size = int(content_length) if content_length is not None else None
    except ValueError:
        body_size = None
    if body_size is None or body_size > packages.MAX_BUNDLE_SIZE + _MAX_MULTIPART_OVERHEAD:
        raise HTTPException(status_code=413, detail="plugin package upload is too large or has no bounded content length")
    try:
        form = await request.form(max_files=1, max_fields=2,
                                  max_part_size=packages.MAX_BUNDLE_SIZE + _MAX_MULTIPART_OVERHEAD)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid plugin package multipart upload") from exc
    upload = form.get("bundle")
    if upload is None or not hasattr(upload, "read"):
        raise HTTPException(status_code=400, detail="a plugin package file is required in the bundle field")
    try:
        content = await upload.read(packages.MAX_BUNDLE_SIZE + 1)
    finally:
        await upload.close()
    if len(content) > packages.MAX_BUNDLE_SIZE:
        raise HTTPException(status_code=413, detail="plugin package exceeds the 2 MiB upload limit")
    try:
        return packages.publish_archive(db, workspace_id, user["id"], content)
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.post("/{workspace_id}/plugins/packages/local", status_code=201)
async def publish_local_plugin_package(workspace_id: int, request: Request,
                                       db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON request body") from exc
    if not isinstance(payload, dict) or set(payload) - {"name"}:
        raise HTTPException(status_code=400, detail="request body must contain only name")
    try:
        return packages.publish_local(db, workspace_id, user["id"], payload.get("name"))
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.delete("/{workspace_id}/plugins/packages/{package_id}", status_code=204)
def delete_plugin_package(workspace_id: int, package_id: str, request: Request,
                          db: Session = Depends(get_db)):
    _user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    try:
        packages.delete_package(db, workspace_id, package_id)
    except packages.PackageError as exc:
        raise _translate(exc) from None
    return Response(status_code=204)


@router.get("/{workspace_id}/plugins/installations")
def list_plugin_installations(workspace_id: int, request: Request,
                              db: Session = Depends(get_db)):
    packages.require_workspace_member(db, workspace_id, request)
    return {"installations": installations.list_installations(db, workspace_id)}


@router.post("/{workspace_id}/plugins/packages/{package_id}/preview")
async def preview_plugin_installation(workspace_id: int, package_id: str, request: Request,
                                      db: Session = Depends(get_db)):
    packages.require_workspace_member(db, workspace_id, request)
    body = await _json_object(request, {"version_id"})
    try:
        return installations.preview(db, workspace_id, package_id, body.get("version_id"))
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.post("/{workspace_id}/plugins/packages/{package_id}/install", status_code=201)
async def install_plugin(workspace_id: int, package_id: str, request: Request,
                         db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    body = await _json_object(request, {
        "version_id", "approved_scopes", "config_values", "secrets",
    })
    try:
        return installations.install(
            db, workspace_id, user["id"], package_id, body.get("version_id"),
            body.get("approved_scopes"), config_values=body.get("config_values", {}),
            secrets=body.get("secrets", {}),
        )
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.post("/{workspace_id}/plugins/installations/{installation_id}/upgrade")
async def upgrade_plugin_installation(workspace_id: int, installation_id: str,
                                      request: Request, db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    body = await _json_object(request, {"version_id", "approved_scopes"})
    try:
        return installations.upgrade(
            db, workspace_id, user["id"], installation_id, body.get("version_id"),
            body.get("approved_scopes"),
        )
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.put("/{workspace_id}/plugins/installations/{installation_id}/config")
async def update_plugin_installation_config(workspace_id: int, installation_id: str,
                                            request: Request, db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    body = await _json_object(request, {"values", "secrets", "clear_secrets"})
    try:
        return installations.update_config(
            db, workspace_id, user["id"], installation_id,
            values=body.get("values", {}), secrets=body.get("secrets", {}),
            clear_secrets=body.get("clear_secrets", []),
        )
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.post("/{workspace_id}/plugins/installations/{installation_id}/enable")
def enable_plugin_installation(workspace_id: int, installation_id: str, request: Request,
                               db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    try:
        return installations.set_enabled(db, workspace_id, user["id"], installation_id, True)
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.post("/{workspace_id}/plugins/installations/{installation_id}/disable")
def disable_plugin_installation(workspace_id: int, installation_id: str, request: Request,
                                db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    try:
        return installations.set_enabled(db, workspace_id, user["id"], installation_id, False)
    except packages.PackageError as exc:
        raise _translate(exc) from None


@router.delete("/{workspace_id}/plugins/installations/{installation_id}", status_code=204)
def uninstall_plugin(workspace_id: int, installation_id: str, request: Request,
                     db: Session = Depends(get_db)):
    user, member = packages.require_workspace_member(db, workspace_id, request)
    packages.require_package_manager(member)
    try:
        installations.uninstall(db, workspace_id, user["id"], installation_id)
    except packages.PackageError as exc:
        raise _translate(exc) from None
    return Response(status_code=204)
