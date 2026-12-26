#!/usr/bin/env python3
"""Paint over an object and it is healed away; one Undo brings it back (needs a display and an engine).

usage: test_paint_remove.py ENGINE_BINARY
"""
import os,sys,shutil,tempfile
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")
from gi.repository import Adw, GLib, Gtk
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"]="1"
tmp=tempfile.mkdtemp(dir=os.environ["TMPDIR"]); os.environ["XDG_CONFIG_HOME"]=tmp+"/x"
from lighthouse_gtk import app as A
from lighthouse_gtk.engine import Engine
import cairo
os.makedirs(tmp+"/p")
surf=cairo.ImageSurface(cairo.FORMAT_RGB24,1500,1000); cr=cairo.Context(surf)
cr.set_source_rgb(0.4,0.5,0.35); cr.paint(); cr.set_source_rgb(0.86,0.16,0.12); cr.rectangle(600,480,300,40); cr.fill()
surf.write_to_png(tmp+"/p/a.png")
e=Engine(tmp+"/cfg",sys.argv[1]); e.call("import_images",folder=tmp+"/p").result(120)
def pump(ms,until=None):
    end=GLib.get_monotonic_time()+ms*1000; c=GLib.MainContext.default()
    while GLib.get_monotonic_time()<end and not (until and until()): c.iteration(False)
    return bool(until and until())
class App(Adw.Application):
    def do_activate(self):
        try:
            w=A.LibraryWindow(self,e); w.set_default_size(1200,800); w.present()
            pump(20000,lambda:w.store.get_n_items()==1); w.open_editor(w.store.get_item(0)); ed=w.editor
            pump(20000,lambda:not ed._loading and ed._last_png is not None); pump(1500)
            ed.tool_btns["Heal"].set_active(True); pump(500)
            ed.spot_panel.paint.set_active(True); pump(500)
            assert not ed.spot_panel.placing
            mv=ed.mask_view; r=mv._rect()
            class G:
                def set_state(s,x): pass
                def get_current_event_state(s): return 0
                def get_last_event(s,a): return None
            x0,y0=r[0]+r[2]*0.40,r[1]+r[3]*0.50
            mv._begin(G(),x0,y0)
            for k in range(1,11): mv._update(G(),r[2]*0.20*k/10,0)
            mv._end(); pump(3000)
            n=len(ed.spot_panel.spots.spots); print("spots",n, flush=True)
            assert n>2 and not ed._removing.shape["points"]
            assert not ed.local_panel.adjustments
            def red():
                im=ed._photo_pixels(300); W,H,rows=im
                return sum(1 for row in rows for x in range(W) if row[3*x]>150 and row[3*x+1]<90)
            print("red pixels left",red(), flush=True)
            assert red()<30
            ed.undo(); pump(3000); assert len(ed.spot_panel.spots.spots)==0 and red()>200, (len(ed.spot_panel.spots.spots),red())
            ed.tool_btns["Heal"].set_active(False); pump(500); assert ed._removing is None
            print("paint to remove ok", flush=True); e.close(); shutil.rmtree(tmp,ignore_errors=True); os._exit(0)
        except BaseException:
            import traceback; traceback.print_exc(); os._exit(1)
App().run([])
