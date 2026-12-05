"""GIF behaviour: remote URL, validation, ephemeral handling."""
import sys, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs import fun_commands
GIF_BYTES = b"GIF89a" + b"\x00" * 100
HTML_BYTES = b"<!DOCTYPE html><html>not a gif</html>"
LFS_BYTES = b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n"
class FakeResp:
    def __init__(self, status, data):
        self.status=status; self._data=data
    async def __aenter__(self): return self
    async def __aexit__(self, *exc): return False
    async def read(self): return self._data
class FakeSession:
    def __init__(self, script):
        self.script=list(script); self.calls=0; self.closed=False
    def get(self, url, timeout=None):
        self.calls+=1
        if self.calls<=len(self.script): status,data=self.script[self.calls-1]
        else: status,data=self.script[-1]
        return FakeResp(status,data)
class FakeMember:
    def __init__(self, uid, name):
        self.id=uid; self.display_name=name; self.mention=f"<@{uid}>"
class FakeCtx:
    def __init__(self, *, interaction=None):
        self.guild=types.SimpleNamespace(id=1); self.author=FakeMember(10,"Author"); self.interaction=interaction; self.sent=[]
    async def send(self, *args, **kwargs): self.sent.append(kwargs)
class FakeDb:
    async def add_fun_slap(self,*a): return None
    async def count_fun_slaps(self,*a): return 3
def collect_strings(obj,_seen=None):
    if _seen is None: _seen=set()
    out=[]
    if id(obj) in _seen: return out
    _seen.add(id(obj))
    if isinstance(obj,str): return [obj]
    if isinstance(obj,(list,tuple,set,frozenset)):
        for i in obj: out+=collect_strings(i,_seen)
        return out
    if isinstance(obj,dict):
        for k,v in obj.items(): out+=collect_strings(k,_seen); out+=collect_strings(v,_seen)
        return out
    if hasattr(obj,"__dict__"):
        for v in vars(obj).values(): out+=collect_strings(v,_seen)
    return out
class FunGifTests(unittest.IsolatedAsyncioTestCase):
    def _cog(self,script):
        cog=fun_commands.FunCommands(types.SimpleNamespace(db=FakeDb())); cog._session=FakeSession(script); return cog
    async def _run(self,cog,ctx):
        await cog._do_action(ctx,"slap",FakeMember(20,"Target")); self.assertEqual(len(ctx.sent),1); return ctx.sent[0]
    async def test_retry_after_404(self):
        cog=self._cog([(404,b""),(200,GIF_BYTES)]); ctx=FakeCtx(); sent=await self._run(cog,ctx)
        self.assertGreaterEqual(cog._session.calls,2); s=collect_strings(sent.get("embed"))
        self.assertTrue(any(x.startswith("http") for x in s)); self.assertNotIn("file",sent); self.assertNotIn("view",sent); self.assertIn("embed",sent)
        self.assertFalse(any("attachment://" in x for x in s))
    async def test_non_gif_rejected_then_retries(self):
        cog=self._cog([(200,HTML_BYTES),(200,LFS_BYTES),(200,GIF_BYTES)]); ctx=FakeCtx(); sent=await self._run(cog,ctx)
        self.assertGreaterEqual(cog._session.calls,3); s=collect_strings(sent.get("embed")); self.assertNotIn("view",sent); self.assertIn("embed",sent)
        self.assertTrue(any(x.startswith("http") for x in s))
    async def test_all_fail_still_sends_url(self):
        cog=self._cog([(404,b"")]); ctx=FakeCtx(); sent=await self._run(cog,ctx)
        s=collect_strings(sent.get("embed")); self.assertTrue(any(x.startswith("http") for x in s)); self.assertNotIn("view",sent); self.assertIn("embed",sent)
        self.assertFalse(any("Failed to load" in x for x in s))
    async def test_prefix_no_ephemeral(self):
        cog=self._cog([]); ctx=FakeCtx(interaction=None); await cog._do_action(ctx,"slap",None)
        self.assertNotIn("ephemeral",ctx.sent[0])
    async def test_slash_ephemeral(self):
        cog=self._cog([]); ctx=FakeCtx(interaction=object()); await cog._do_action(ctx,"slap",None)
        self.assertTrue(ctx.sent[0].get("ephemeral"))
if __name__=="__main__": unittest.main()
