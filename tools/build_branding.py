#!/usr/bin/env python3
"""Brand assets for the Pillow-only texture build, and the system SVG rasterizer.

The event horizon itself is ray-traced offline by ``render_cosmos.py``; the
committed masters live in ``tools/art`` and this module only loads them.
"""
import ctypes as C
from ctypes.util import find_library
import io
from pathlib import Path
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

class Rectangle(C.Structure):
    _fields_ = [('x', C.c_double), ('y', C.c_double),
                ('width', C.c_double), ('height', C.c_double)]


def rasterize(source, width, height):
    """Use the installed SVG engine, including Gaussian filters and masks."""
    svg_library = C.CDLL(find_library('rsvg-2'))
    cairo = C.CDLL(find_library('cairo'))
    objects = C.CDLL(find_library('gobject-2.0'))
    svg_library.rsvg_handle_new_from_data.argtypes = [C.c_char_p, C.c_size_t, C.POINTER(C.c_void_p)]
    svg_library.rsvg_handle_new_from_data.restype = C.c_void_p
    svg_library.rsvg_handle_render_document.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(Rectangle), C.POINTER(C.c_void_p)]
    svg_library.rsvg_handle_render_document.restype = C.c_int
    cairo.cairo_image_surface_create.argtypes = [C.c_int, C.c_int, C.c_int]
    cairo.cairo_image_surface_create.restype = C.c_void_p
    cairo.cairo_create.argtypes = [C.c_void_p]
    cairo.cairo_create.restype = C.c_void_p
    cairo.cairo_surface_write_to_png.argtypes = [C.c_void_p, C.c_char_p]
    cairo.cairo_surface_write_to_png.restype = C.c_int
    cairo.cairo_destroy.argtypes = [C.c_void_p]
    cairo.cairo_surface_destroy.argtypes = [C.c_void_p]
    objects.g_object_unref.argtypes = [C.c_void_p]
    data = source.encode('utf-8')
    error = C.c_void_p()
    handle = svg_library.rsvg_handle_new_from_data(data, len(data), C.byref(error))
    if not handle:
        raise RuntimeError('SVG document could not be parsed')
    surface = cairo.cairo_image_surface_create(0, width, height)
    context = cairo.cairo_create(surface)
    try:
        if not svg_library.rsvg_handle_render_document(handle, context,
                C.byref(Rectangle(0, 0, width, height)), C.byref(error)):
            raise RuntimeError('SVG document could not be rendered')
        with tempfile.TemporaryDirectory(prefix='starlight-brand-') as scratch:
            target = Path(scratch) / 'render.png'
            if cairo.cairo_surface_write_to_png(surface, str(target).encode()):
                raise RuntimeError('PNG could not be written')
            return Image.open(io.BytesIO(target.read_bytes())).convert('RGBA')
    finally:
        cairo.cairo_destroy(context)
        cairo.cairo_surface_destroy(surface)
        objects.g_object_unref(handle)


ART = ROOT / 'tools/art'


def art(name):
    """A committed ray-traced master from tools/render_cosmos.py (rendered offline with NumPy)."""
    with Image.open(ART / name) as image:
        return image.convert('RGBA')


def emblem(size):
    """The tint-ready event horizon emblem, square, at any size."""
    return art('emblem_square.png').resize((size, size), Image.Resampling.LANCZOS)
