"""FastAPI application for multi-user LAN/Cloudflare HTTPS video transfers."""

from contextlib import asynccontextmanager
import io
from pathlib import Path
import secrets

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import qrcode
from qrcode.image.svg import SvgPathImage

from backend.auth import AuthStore, User
from backend.config import (
    CHUNK_SIZE,
    DB_PATH,
    FRONTEND_DIR,
    HOST,
    PORT,
    RECENT_LIMIT,
    SESSION_COOKIE_NAME,
    SESSION_TTL_DAYS,
    UPLOAD_BASE_DIR,
)
from backend.utils import (
    build_target_dir,
    get_local_ip,
    is_valid_video_file,
    list_recent_files,
    resolve_safe_download_path,
    resolve_unique_path,
    sanitize_filename,
    sanitize_tag,
)


class RegisterPayload(BaseModel):
    username: str
    password: str
    display_name: str = ""


class LoginPayload(BaseModel):
    username: str
    password: str


class ChunkInitPayload(BaseModel):
    filename: str
    content_type: str = ""
    tag: str = ""


class ChunkCompletePayload(BaseModel):
    upload_id: str


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


def _resolve_access_url(request: Request) -> str:
    forwarded_proto = (
        request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    )
    forwarded_host = (
        request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    )
    host_header = forwarded_host or request.headers.get("host", "").strip()
    if forwarded_proto == "https" and host_header:
        return f"https://{host_header}"
    if host_header and not host_header.startswith(("localhost", "127.0.0.1")):
        scheme = "https" if _is_https_request(request) else "http"
        return f"{scheme}://{host_header}"
    return f"http://{get_local_ip()}:{PORT}"


def _set_session_cookie(response: Response, request: Request, raw_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        max_age=SESSION_TTL_DAYS * 86400,
        path="/",
    )


async def _save_upload_streaming(
    upload_file: UploadFile, target_path: Path, chunk_size: int = CHUNK_SIZE
) -> int:
    """Stream an UploadFile to disk via a `.part` temp file, returning total bytes written."""
    part_path = target_path.with_name(target_path.name + ".part")
    total_bytes = 0
    try:
        with part_path.open("wb") as out_file:
            while True:
                chunk = await upload_file.read(chunk_size)
                if not chunk:
                    break
                out_file.write(chunk)
                total_bytes += len(chunk)
        part_path.replace(target_path)
        return total_bytes
    except Exception:
        if part_path.exists():
            part_path.unlink(missing_ok=True)
        raise


def create_app(
    upload_base_dir: Path | None = None, db_path: Path | None = None
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_upload_dir = (upload_base_dir or UPLOAD_BASE_DIR).resolve()
    resolved_db_path = (db_path or DB_PATH).resolve()
    auth_store = AuthStore(resolved_db_path)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        resolved_upload_dir.mkdir(parents=True, exist_ok=True)
        local_ip = get_local_ip()
        print("\n" + "=" * 60)
        print("  VideoDrop - Servidor pronto para receber e enviar vídeos")
        print(f"  Acesse na LAN:     http://{local_ip}:{PORT}")
        print(f"  Acesse neste PC:   http://localhost:{PORT}")
        print(f"  Pasta base:        {resolved_upload_dir}")
        print("=" * 60 + "\n")
        yield

    application = FastAPI(
        title="VideoDrop",
        description="Transferência segura de vídeos pesados entre celular e PC.",
        version="2.0.0",
        lifespan=lifespan,
    )
    application.state.upload_base_dir = resolved_upload_dir
    application.state.auth_store = auth_store
    application.state.pending_uploads = {}

    if FRONTEND_DIR.exists():
        application.mount(
            "/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static"
        )

    def get_optional_user(request: Request) -> User | None:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        return auth_store.get_user_by_session(token)

    def get_current_user(request: Request) -> User:
        user = get_optional_user(request)
        if user is None:
            raise HTTPException(
                status_code=401, detail="Autenticação necessária. Faça login."
            )
        return user

    def _user_root(user: User) -> Path:
        root = application.state.upload_base_dir / user.username
        root.mkdir(parents=True, exist_ok=True)
        return root

    @application.get("/", include_in_schema=False)
    async def index():
        return FileResponse(FRONTEND_DIR / "index.html")

    @application.get("/api/info")
    async def server_info(
        request: Request, user: User | None = Depends(get_optional_user)
    ):
        local_ip = get_local_ip()
        access_url = _resolve_access_url(request)
        upload_dir = (
            application.state.upload_base_dir / user.username
            if user
            else application.state.upload_base_dir
        )
        return {
            "host": HOST,
            "local_ip": local_ip,
            "port": PORT,
            "url": access_url,
            "lan_url": f"http://{local_ip}:{PORT}",
            "https_active": _is_https_request(request),
            "upload_dir": str(upload_dir),
        }

    @application.get("/api/qr")
    async def server_qr(request: Request):
        url = _resolve_access_url(request)
        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(image_factory=SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return Response(content=buf.getvalue(), media_type="image/svg+xml")

    @application.post("/api/auth/register")
    async def register(payload: RegisterPayload, request: Request, response: Response):
        try:
            user = auth_store.register_user(
                payload.username, payload.password, payload.display_name
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        _user_root(user)
        raw_token = auth_store.create_session(user.id)
        _set_session_cookie(response, request, raw_token)
        return {
            "user": {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
            }
        }

    @application.post("/api/auth/login")
    async def login(payload: LoginPayload, request: Request, response: Response):
        user = auth_store.authenticate(payload.username, payload.password)
        if user is None:
            raise HTTPException(
                status_code=401, detail="Usuário ou senha inválidos."
            )
        raw_token = auth_store.create_session(user.id)
        _set_session_cookie(response, request, raw_token)
        return {
            "user": {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
            }
        }

    @application.post("/api/auth/logout")
    async def logout(request: Request, response: Response):
        token = request.cookies.get(SESSION_COOKIE_NAME)
        auth_store.delete_session(token)
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return {"ok": True}

    @application.get("/api/auth/me")
    async def auth_me(user: User = Depends(get_current_user)):
        return {
            "user": {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
            }
        }

    @application.get("/api/recent")
    async def recent_files(user: User = Depends(get_current_user)):
        user_dir = _user_root(user)
        files = list_recent_files(user_dir, RECENT_LIMIT)
        return {"files": files}

    @application.get("/api/download")
    async def download_video(
        path: str = Query(..., min_length=1),
        user: User = Depends(get_current_user),
    ):
        user_dir = _user_root(user)
        target_path = resolve_safe_download_path(user_dir, path)
        if target_path is None:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        return FileResponse(
            path=target_path,
            filename=target_path.name,
            media_type="application/octet-stream",
        )

    @application.get("/api/stream")
    async def stream_video(
        path: str = Query(..., min_length=1),
        user: User = Depends(get_current_user),
    ):
        user_dir = _user_root(user)
        target_path = resolve_safe_download_path(user_dir, path)
        if target_path is None:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        return FileResponse(path=target_path)

    @application.delete("/api/file")
    async def delete_video(
        path: str = Query(..., min_length=1),
        user: User = Depends(get_current_user),
    ):
        user_dir = _user_root(user)
        target_path = resolve_safe_download_path(user_dir, path)
        if target_path is None:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        target_path.unlink(missing_ok=True)
        return {"ok": True}

    @application.post("/api/upload")
    async def upload_videos(
        files: list[UploadFile] = File(...),
        tag: str = Form(""),
        user: User = Depends(get_current_user),
    ):
        user_dir = _user_root(user)
        clean_tag = sanitize_tag(tag)
        target_dir = build_target_dir(user_dir, clean_tag)
        target_dir.mkdir(parents=True, exist_ok=True)

        results: list[dict] = []
        for upload_file in files:
            original_name = upload_file.filename or "video.mp4"
            safe_name = sanitize_filename(original_name)

            if not is_valid_video_file(safe_name, upload_file.content_type):
                await upload_file.close()
                results.append(
                    {
                        "filename": original_name,
                        "saved_as": None,
                        "relative_path": None,
                        "size_bytes": 0,
                        "status": "error",
                        "error": "Formato não suportado. Envie arquivos de vídeo.",
                    }
                )
                continue

            dest_path = resolve_unique_path(target_dir, safe_name)
            try:
                size_bytes = await _save_upload_streaming(upload_file, dest_path)
                rel_path = str(dest_path.relative_to(user_dir)).replace("\\", "/")
                results.append(
                    {
                        "filename": original_name,
                        "saved_as": dest_path.name,
                        "relative_path": rel_path,
                        "size_bytes": size_bytes,
                        "status": "success",
                        "error": None,
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "filename": original_name,
                        "saved_as": None,
                        "relative_path": None,
                        "size_bytes": 0,
                        "status": "error",
                        "error": f"Falha ao salvar arquivo: {exc}",
                    }
                )
            finally:
                await upload_file.close()

        return {"tag": clean_tag, "results": results}

    @application.post("/api/upload/init")
    async def upload_chunk_init(
        payload: ChunkInitPayload,
        user: User = Depends(get_current_user),
    ):
        safe_name = sanitize_filename(payload.filename)
        if not is_valid_video_file(safe_name, payload.content_type):
            raise HTTPException(
                status_code=400,
                detail="Formato não suportado. Envie arquivos de vídeo.",
            )

        user_dir = _user_root(user)
        tmp_dir = user_dir / ".tmp_chunks"
        tmp_dir.mkdir(parents=True, exist_ok=True)

        upload_id = secrets.token_urlsafe(24)
        part_path = tmp_dir / f"{upload_id}.part"
        part_path.touch()

        application.state.pending_uploads[upload_id] = {
            "user_id": user.id,
            "user_dir": user_dir,
            "filename": payload.filename or safe_name,
            "safe_name": safe_name,
            "tag": sanitize_tag(payload.tag),
            "part_path": part_path,
            "bytes_written": 0,
        }
        return {"upload_id": upload_id}

    @application.get("/api/upload/status/{upload_id}")
    async def upload_chunk_status(
        upload_id: str,
        user: User = Depends(get_current_user),
    ):
        meta = application.state.pending_uploads.get(upload_id)
        if not meta or meta["user_id"] != user.id:
            raise HTTPException(
                status_code=404, detail="Sessão de upload não encontrada."
            )
        return {"upload_id": upload_id, "bytes_written": meta["bytes_written"]}

    @application.post("/api/upload/chunk")
    async def upload_chunk_part(
        upload_id: str = Form(...),
        chunk: UploadFile = File(...),
        user: User = Depends(get_current_user),
    ):
        meta = application.state.pending_uploads.get(upload_id)
        if not meta or meta["user_id"] != user.id:
            await chunk.close()
            raise HTTPException(
                status_code=404, detail="Sessão de upload não encontrada."
            )

        part_path: Path = meta["part_path"]
        written = 0
        try:
            with part_path.open("ab") as out_file:
                while True:
                    piece = await chunk.read(CHUNK_SIZE)
                    if not piece:
                        break
                    out_file.write(piece)
                    written += len(piece)
            meta["bytes_written"] += written
        finally:
            await chunk.close()

        return {"bytes_written": meta["bytes_written"]}

    @application.post("/api/upload/complete")
    async def upload_chunk_complete(
        payload: ChunkCompletePayload,
        user: User = Depends(get_current_user),
    ):
        meta = application.state.pending_uploads.get(payload.upload_id)
        if not meta or meta["user_id"] != user.id:
            raise HTTPException(
                status_code=404, detail="Sessão de upload não encontrada."
            )

        application.state.pending_uploads.pop(payload.upload_id, None)
        user_dir: Path = meta["user_dir"]
        part_path: Path = meta["part_path"]
        target_dir = build_target_dir(user_dir, meta["tag"])
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_path = resolve_unique_path(target_dir, meta["safe_name"])

        try:
            part_path.replace(dest_path)
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500, detail=f"Falha ao finalizar upload: {exc}"
            ) from exc

        rel_path = str(dest_path.relative_to(user_dir)).replace("\\", "/")
        return {
            "tag": meta["tag"],
            "result": {
                "filename": meta["filename"],
                "saved_as": dest_path.name,
                "relative_path": rel_path,
                "size_bytes": meta["bytes_written"],
                "status": "success",
                "error": None,
            },
        }

    @application.delete("/api/upload/{upload_id}")
    async def upload_chunk_abort(
        upload_id: str, user: User = Depends(get_current_user)
    ):
        meta = application.state.pending_uploads.get(upload_id)
        if not meta or meta["user_id"] != user.id:
            return {"ok": True}
        application.state.pending_uploads.pop(upload_id, None)
        meta["part_path"].unlink(missing_ok=True)
        return {"ok": True}

    return application


app = create_app()
