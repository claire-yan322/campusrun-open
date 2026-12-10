# -*- coding: utf-8 -*-
import json
import os
import shutil
import subprocess
import sys
from typing import Optional

try:
    from .config import LOGIN_CAPTCHA_ID
    from .models import GeetestResult
except (ImportError, ValueError):
    from config import LOGIN_CAPTCHA_ID
    from models import GeetestResult


def _is_android() -> bool:
    """Chaquopy 环境：有 java 模块且平台是 linux。"""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import java  # noqa: F401
        return True
    except Exception:
        return False


class GeetestV4Solver:
    """极验 4 代滑块求解封装器"""

    def __init__(self,
                 node_executable: Optional[str] = None,
                 solver_script: Optional[str] = None):
        if node_executable is None:
            node_executable = self._detect_node_executable()
        self.node_executable = node_executable
        if solver_script is None:
            solver_script = self._locate_solver_script()
        self.solver_script = solver_script

    @staticmethod
    def _runtime_roots():
        """打包成 exe 后，js 与 node_modules 在 exe 同级目录，不在 __file__ 旁边。"""
        roots = []
        if getattr(sys, "frozen", False):
            roots.append(os.path.dirname(os.path.abspath(sys.executable)))
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                roots.append(meipass)
        roots.append(os.path.dirname(os.path.abspath(__file__)))
        return roots

    @classmethod
    def _locate_solver_script(cls):
        env_js = os.environ.get("GEETEST_SOLVER")
        if env_js and os.path.isfile(env_js):
            return env_js
        for root in cls._runtime_roots():
            for sub in ("login", ""):
                cand = os.path.join(root, sub, "geetest_solver.js") if sub else os.path.join(root, "geetest_solver.js")
                if os.path.isfile(cand):
                    return cand
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "geetest_solver.js")

    @classmethod
    def _detect_node_executable(cls) -> str:
        # 0. 包内自带的 node（bin\node.exe），保证没装 Node 的机器也能跑
        for _root in cls._runtime_roots():
            for sub in ("bin", ""):
                cand = os.path.join(_root, sub, "node.exe") if sub else os.path.join(_root, "node.exe")
                if os.path.isfile(cand):
                    return cand

        # 1. 优先读取环境变量指定的路径
        env_node = os.environ.get("NODE_EXECUTABLE") or os.environ.get("NODE_BIN")
        if env_node:
            return env_node

        # 2. 从系统 PATH 动态检测 node 或 nodejs (跨平台兼容 Linux/macOS/Windows)
        for name in ("node", "nodejs"):
            found = shutil.which(name)
            if found:
                return found

        # 3. 常见平台默认安装路径回退
        fallbacks = [
            r"D:/Program Files/nodejs/node.exe",
            r"C:/Program Files/nodejs/node.exe",
            "/usr/bin/node",
            "/usr/local/bin/node",
            "/usr/bin/nodejs",
        ]
        for p in fallbacks:
            if os.path.isfile(p):
                return p

        return "node"

    def solve(self, captcha_id: str = LOGIN_CAPTCHA_ID, timeout_sec: int = 60) -> GeetestResult:
        if _is_android():
            return self._solve_android(captcha_id, timeout_sec)
        """调用无头 Chromium 求解极验滑块并解析结果"""
        if not os.path.isfile(self.solver_script):
            raise FileNotFoundError(f"极验求解脚本不存在: {self.solver_script}")

        executable = self.node_executable
        resolved = shutil.which(executable) or (executable if os.path.isfile(executable) else None)
        if not resolved:
            raise FileNotFoundError(
                f"未找到 Node.js 可执行文件 ({self.node_executable})，请确保已安装 Node.js 并将其加入 PATH，或通过环境变量 NODE_EXECUTABLE 指定完整路径。"
            )

        cmd = [resolved, self.solver_script, captcha_id]
        env = os.environ.copy()

        # 优化 Node.js 模块查找路径：若未指定 NODE_PATH，补充当前工作区与常见全局路径
        extra_node_paths = []
        if "NODE_PATH" in env and env["NODE_PATH"]:
            extra_node_paths.append(env["NODE_PATH"])

        candidate_node_paths = []
        # 打包后：exe 同级的 login\node_modules
        for _root in self._runtime_roots():
            candidate_node_paths.append(os.path.join(_root, "login", "node_modules"))
            candidate_node_paths.append(os.path.join(_root, "node_modules"))
        candidate_node_paths += [
            r"D:/Work/Tools/Node/npm-global/node_modules",
            r"D:/Work/Tools/Node/npm-global/node_modules/@playwright/mcp/node_modules"
        ]
        for cnp in candidate_node_paths:
            if os.path.isdir(cnp) and cnp not in extra_node_paths:
                extra_node_paths.append(cnp)

        if extra_node_paths:
            env["NODE_PATH"] = os.pathsep.join(extra_node_paths)

        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_sec
        )

        for line in proc.stdout.splitlines():
            if line.startswith("FINAL_RESULT:"):
                raw_json = line[len("FINAL_RESULT:"):].strip()
                res = json.loads(raw_json)
                return GeetestResult(
                    captcha_id=res.get("captcha_id", captcha_id),
                    lot_number=res.get("lot_number", ""),
                    pass_token=res.get("pass_token", ""),
                    gen_time=res.get("gen_time", ""),
                    captcha_output=res.get("captcha_output", "")
                )

        raise RuntimeError(f"极验滑块识别失败 (退出码 {proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")

    def _solve_android(self, captcha_id: str, timeout_sec: int) -> GeetestResult:
        """在 Android WebView 里过滑块（可信触摸注入），再取回凭据。"""
        from java import jclass

        solver = jclass("com.yjy.campusrun.SliderSolver")
        raw = solver.solveBlocking(captcha_id, int(timeout_sec * 1000))
        data = json.loads(str(raw))
        if data.get("error"):
            raise RuntimeError("滑块失败: %s" % data["error"])
        return GeetestResult(
            captcha_id=captcha_id,
            lot_number=data.get("lot_number", ""),
            pass_token=data.get("pass_token", ""),
            gen_time=data.get("gen_time", ""),
            captcha_output=data.get("captcha_output", ""),
        )
