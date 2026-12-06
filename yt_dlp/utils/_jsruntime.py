from __future__ import annotations

import abc
import dataclasses
import functools
import os
import sys
import sysconfig

from ctypes import cdll

from ._utils import _get_exe_version_output, detect_exe_version, version_tuple


_FALLBACK_PATHEXT = ('.COM', '.EXE', '.BAT', '.CMD')


def _find_exe(basename: str) -> str:
    # Check in Python "scripts" path, e.g. for pipx-installed binaries
    binary = os.path.join(
        sysconfig.get_path('scripts'),
        basename + sysconfig.get_config_var('EXE'))
    if os.access(binary, os.F_OK | os.X_OK) and not os.path.isdir(binary):
        return binary

    if os.name != 'nt':
        return basename

    paths: list[str] = []

    # binary dir
    if getattr(sys, 'frozen', False):
        paths.append(os.path.dirname(sys.executable))
    # cwd
    paths.append(os.getcwd())
    # PATH items
    if path := os.environ.get('PATH'):
        paths.extend(filter(None, path.split(os.path.pathsep)))

    pathext = os.environ.get('PATHEXT')
    if pathext is None:
        exts = _FALLBACK_PATHEXT
    else:
        exts = tuple(ext for ext in pathext.split(os.pathsep) if ext)

    visited = set()
    for path in map(os.path.realpath, paths):
        normed = os.path.normcase(path)
        if normed in visited:
            continue
        visited.add(normed)

        for ext in exts:
            binary = os.path.join(path, f'{basename}{ext}')
            if os.access(binary, os.F_OK | os.X_OK) and not os.path.isdir(binary):
                return binary

    return basename


def _determine_runtime_path(path, basename):
    if not path:
        return _find_exe(basename)
    if os.path.isdir(path):
        return os.path.join(path, basename)
    return path


@dataclasses.dataclass(frozen=True)
class JsRuntimeInfo:
    name: str
    path: str
    version: str
    version_tuple: tuple[int, ...]
    supported: bool = True


class JsRuntime(abc.ABC):
    def __init__(self, path=None):
        self._path = path

    @functools.cached_property
    def info(self) -> JsRuntimeInfo | None:
        return self._info()

    @abc.abstractmethod
    def _info(self) -> JsRuntimeInfo | None:
        raise NotImplementedError


class DenoJsRuntime(JsRuntime):
    MIN_SUPPORTED_VERSION = (2, 3, 0)

    def _info(self):
        path = _determine_runtime_path(self._path, 'deno')
        out = _get_exe_version_output(path, ['--version'])
        if not out:
            return None
        version = detect_exe_version(out, r'^deno (\S+)', 'unknown')
        vt = version_tuple(version, lenient=True)
        return JsRuntimeInfo(
            name='deno', path=path, version=version, version_tuple=vt,
            supported=vt >= self.MIN_SUPPORTED_VERSION)


class BunJsRuntime(JsRuntime):
    MIN_SUPPORTED_VERSION = (1, 2, 11)

    def _info(self):
        path = _determine_runtime_path(self._path, 'bun')
        out = _get_exe_version_output(path, ['--version'])
        if not out:
            return None
        version = detect_exe_version(out, r'^(\S+)', 'unknown')
        vt = version_tuple(version, lenient=True)
        return JsRuntimeInfo(
            name='bun', path=path, version=version, version_tuple=vt,
            supported=vt >= self.MIN_SUPPORTED_VERSION)


class NodeJsRuntime(JsRuntime):
    MIN_SUPPORTED_VERSION = (22, 0, 0)

    def _info(self):
        path = _determine_runtime_path(self._path, 'node')
        out = _get_exe_version_output(path, ['--version'])
        if not out:
            return None
        version = detect_exe_version(out, r'^v(\S+)', 'unknown')
        vt = version_tuple(version, lenient=True)
        return JsRuntimeInfo(
            name='node', path=path, version=version, version_tuple=vt,
            supported=vt >= self.MIN_SUPPORTED_VERSION)


class QuickJsRuntime(JsRuntime):
    MIN_SUPPORTED_VERSION = (2023, 12, 9)

    def _info(self):
        path = _determine_runtime_path(self._path, 'qjs')
        # quickjs does not have --version and --help returns a status code of 1
        out = _get_exe_version_output(path, ['--help'], ignore_return_code=True)
        if not out:
            return None
        is_ng = 'QuickJS-ng' in out

        version = detect_exe_version(out, r'^QuickJS(?:-ng)?\s+version\s+(\S+)', 'unknown')
        vt = version_tuple(version, lenient=True)
        if is_ng:
            return JsRuntimeInfo(
                name='quickjs-ng', path=path, version=version, version_tuple=vt,
                supported=vt > (0,))
        return JsRuntimeInfo(
            name='quickjs', path=path, version=version, version_tuple=vt,
            supported=vt >= self.MIN_SUPPORTED_VERSION)


class JavaScriptCoreRuntime(JsRuntime):
    MIN_SUPPORTED_VERSION_SAFARI = (17613, 1, 17)  # Safari 15.4
    MIN_SUPPORTED_VERSION_GTK = (2, 33, 90)  # 2.33.3 is missing Object.hasOwn

    def _info(self):
        lib = None
        if self._path:
            # JSC can have many different library names so only full paths are supported
            path = self._path
            try:
                lib = cdll.LoadLibrary(path)
            except OSError:
                return None
        else:
            if os.name == 'posix':
                if os.uname().sysname == 'Darwin':
                    # JSC version is stored in a plist in the framework
                    # It matches the Safari versions listed on https://developer.apple.com/documentation/safari-release-notes
                    import plistlib
                    with open('/System/Library/Frameworks/JavaScriptCore.framework/Resources/Info.plist', 'rb') as file:
                        version = plistlib.load(file).get('CFBundleVersion', 'unknown')
                    vt = version_tuple(version, lenient=True)
                    return JsRuntimeInfo(
                        name='javascriptcore',
                        path='/System/Library/Frameworks/JavaScriptCore.framework/JavaScriptCore',
                        version='Safari-' + version,
                        version_tuple=vt,
                        supported=vt >= self.MIN_SUPPORTED_VERSION_SAFARI)
                else:
                    names = [
                        'libjavascriptcoregtk-6.0.so.1',
                        'libjavascriptcoregtk-4.1.so.0',
                        'libjavascriptcoregtk-4.0.so.18',
                    ]
            else:
                names = []
            for name in names:
                try:
                    lib = cdll.LoadLibrary(name)
                    path = name
                    break
                except OSError:
                    continue
            else:
                return None
        try:
            # JSC GTK has version functions
            vt = (lib.jsc_get_major_version(), lib.jsc_get_minor_version(), lib.jsc_get_micro_version())
        except AttributeError:
            return None

        return JsRuntimeInfo(
            name='javascriptcore',
            path=path,
            version='GTK-' + '.'.join(str(x) for x in vt),
            version_tuple=vt,
            supported=vt >= self.MIN_SUPPORTED_VERSION_GTK)
