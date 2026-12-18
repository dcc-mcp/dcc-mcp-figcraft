"""Core lifecycle, readiness and Skills; upstream owns the design engine."""

from __future__ import annotations

from contextvars import ContextVar
from pathlib import Path
from typing import Any

from dcc_mcp_core import AdapterReadinessBinder, DccServerOptions, HostExecutionBridge
from dcc_mcp_core.server import run_skill_script
from dcc_mcp_core.server_base import DccServerBase

from . import __version__
from .native import NativeSession, SessionConfig

active_server: ContextVar[FigCraftMcpServer | None] = ContextVar("figcraft_server", default=None)


class FigCraftMcpServer(DccServerBase):
    def __init__(
        self,
        *,
        cli: str | Path | None = None,
        workspace: str | Path,
        input_paths: dict[str, str | Path] | None = None,
        timeout: float = 30,
        port: int | None = None,
        gateway_port: int = 0,
        registry_dir: str | None = None,
        enable_gateway_failover: bool = False,
        enable_file_logging: bool = False,
        enable_job_persistence: bool = False,
        enable_telemetry: bool = False,
        enable_checkpoint_persistence: bool = False,
        enable_checkpoint_tools: bool = False,
    ):
        self.cleanup_errors: list[dict[str, str]] = []
        self.native = NativeSession(SessionConfig(cli=cli, workspace=workspace, timeout=timeout))
        try:
            self.input_receipts = [
                self.native.stage_input(source, name) for name, source in (input_paths or {}).items()
            ]
            options = DccServerOptions.from_env(
                "figcraft",
                Path(__file__).resolve().parent / "skills",
                server_name="dcc-mcp-figcraft",
                server_version=__version__,
                port=port,
                instance_type="standalone",
                execution_bridge=HostExecutionBridge(runner=self._run_skill, default_thread_affinity="any"),
                gateway_remote_host="127.0.0.1",
                gateway_remote_port=0,
                gateway_port=gateway_port,
                registry_dir=registry_dir,
                enable_gateway_failover=enable_gateway_failover,
                enable_file_logging=enable_file_logging,
                enable_job_persistence=enable_job_persistence,
                enable_telemetry=enable_telemetry,
                enable_checkpoint_persistence=enable_checkpoint_persistence,
                enable_checkpoint_tools=enable_checkpoint_tools,
            )
            super().__init__(options)
            self.register_builtin_actions(include_bundled=False)
        except BaseException as primary:
            self._close_native("constructor", primary)
            raise

    def _close_native(self, phase, primary=None):
        """Keep a lifecycle failure primary and retain cleanup separately."""
        try:
            self.native.close()
        except BaseException as cleanup:
            try:
                message = str(cleanup)[:1500]
            except BaseException:
                message = "cleanup error text is unavailable"
            receipt = {"phase": phase, "type": type(cleanup).__name__, "message": message}
            self.cleanup_errors.append(receipt)
            if primary is None:
                raise
            # Constructor failure may leave no caller-visible server instance.
            # The original exception therefore carries the same diagnostics.
            try:
                primary.__dict__.setdefault("dcc_mcp_cleanup_errors", []).append(receipt)
            except Exception:
                pass

    def _run_skill(self, script_path: str, params: Any) -> Any:
        token = active_server.set(self)
        try:
            return run_skill_script(script_path, params)
        finally:
            active_server.reset(token)

    def start(self, **kwargs):
        if self._handle is not None:
            return self._handle
        try:
            # A filesystem hint is not host readiness: prove the native MCP
            # identity and live schema handshake before advertising ready.
            self.native.list_tools()
            self._readiness = AdapterReadinessBinder.bind_headless(
                self, dcc_ready_probe=lambda: self.native.state == "ready"
            )
            return super().start(**kwargs)
        except BaseException as primary:
            self._close_native("start", primary)
            raise

    def stop(self, **kwargs):
        try:
            result = super().stop(**kwargs)
        except BaseException as primary:
            self._close_native("stop", primary)
            raise
        self._close_native("stop")
        return result


def dispatch(action: str, **params) -> dict:
    instance = active_server.get()
    if instance is None:
        raise RuntimeError("FigCraft action requires its owning Core server context")
    if action == "native_tools":
        return {"tools": instance.native.list_tools(), "server_info": instance.native.server_info}
    if action == "native_describe":
        return instance.native.describe_tool(params["name"])
    if action == "native_call":
        try:
            return instance.native.call(params["name"], params.get("arguments", {}))
        finally:
            if hasattr(instance, "_readiness"):
                instance._readiness.refresh_dcc_ready()
    raise ValueError("unknown adapter action")
