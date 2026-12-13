# headless stand-in for wxPython: Ink/Stitch imports its GUI at load; nothing is drawn
import importlib.abc
import importlib.machinery
import sys
import types

_CACHE = {}
def _cls(name):
    if name not in _CACHE:
        _CACHE[name] = _Meta(name, (_Dummy,), {})
    return _CACHE[name]

class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _cls(cls.__name__ + '.' + name)
    def __or__(cls, o): return 0
    __ror__ = __or__

class _Dummy(metaclass=_Meta):
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return _Dummy()
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _Dummy()
    def __iter__(self): return iter((_Dummy, _Dummy))
    def __or__(self, o): return 0
    __ror__ = __or__

class _Mod(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _cls(self.__name__ + '.' + name)

class _Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path, target=None):
        if fullname.startswith('wx.'):
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)
    def create_module(self, spec):
        m = _Mod(spec.name); m.__path__ = []; return m
    def exec_module(self, m): pass

sys.meta_path.insert(0, _Finder())
sys.modules[__name__].__class__ = _Mod
