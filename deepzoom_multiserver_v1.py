#!/usr/bin/env python
#
# deepzoom_multiserver - Example web application for viewing multiple slides
#
# Copyright (c) 2010-2015 Carnegie Mellon University
# Copyright (c) 2021-2023 Benjamin Gilbert
#
# This library is free software; you can redistribute it and/or modify it
# under the terms of version 2.1 of the GNU Lesser General Public License
# as published by the Free Software Foundation.
#
# This library is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
# or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU Lesser General Public
# License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this library; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

from argparse import ArgumentParser
import base64
from collections import OrderedDict
from io import BytesIO
import os
from threading import Lock
import zlib

from PIL import ImageCms
from flask import Flask, abort, make_response, render_template, url_for




###########Coversion SVS  Starts###########


import os
import tempfile # For managing temporary files
import shutil   # For cleaning up directories
# ... other imports ...

try:
    import pyvips
except ImportError:
    print("Warning: pyvips not installed. On-the-fly conversion to pyramidal formats will not be available.")
    pyvips = None # Set to None if not available

# --- Configuration for Temporary Storage ---
TEMP_SVS_DIR = os.path.join(tempfile.gettempdir(), 'deepzoom_converted_slides')
os.makedirs(TEMP_SVS_DIR, exist_ok=True) # Ensure temp directory exists

# Optional: Cleanup on server start (or implement more robust cleanup)
def cleanup_temp_svs_dir():
    if os.path.exists(TEMP_SVS_DIR):
        print(f"Cleaning up temporary directory: {TEMP_SVS_DIR}")
        shutil.rmtree(TEMP_SVS_DIR)
        os.makedirs(TEMP_SVS_DIR, exist_ok=True) # Recreate empty directory

# Call cleanup on app startup
# app = create_app(...)
# with app.app_context(): # Run this in a Flask context if needed or before app.run
#    cleanup_temp_svs_dir()


# --- New Conversion Function ---
def convert_to_deepzoom_tiff(input_path):
    if not pyvips:
        raise ImportError("pyvips is not installed, cannot perform on-the-fly conversion.")
    print("Input Path"+str(input_path))
    original_filename = os.path.basename(input_path)
    # Create a unique temporary filename for the converted TIFF
    # Using .tif for general pyramidal TIFF, can be adapted
    output_filename = f"{os.path.splitext(original_filename)[0]}_converted.tif"
    output_path = os.path.join(TEMP_SVS_DIR, output_filename)

    if os.path.exists(output_path):
        print(f"Using existing converted file: {output_path}")
        return output_path # If already converted, use the existing one

    print(f"Converting {input_path} to Deep Zoom compatible TIFF: {output_path}")
    try:
        image = pyvips.Image.new_from_file(input_path, access='sequential')

        # Build a Deep Zoom pyramid
        # This creates a multi-resolution TIFF with appropriate properties for OpenSlide
        image.tiffsave(
            output_path,
            tile=True,
            tile_width=256,
            tile_height=256,
            pyramid=True,
            compression='jpeg',
            Q=75,
            bigtiff=True # Use bigtiff for very large images
        )
        print(f"Conversion successful: {output_path}")
        return output_path
    except pyvips.Error as e:
        print(f"Error during VIPS conversion for {input_path}: {e}")
        return None # Indicate conversion failure


# --- Modify get_slide function in create_app ---
def create_app(config=None, config_file=None):
    # ... (existing app setup) ...

    # Helper functions
    def get_slide(path):
        original_path = os.path.abspath(os.path.join(app.basedir, path))
        if not original_path.startswith(app.basedir + os.path.sep):
            abort(404)
        if not os.path.exists(original_path):
            abort(404)

        current_slide_path = original_path

        # Determine if conversion is needed
        # You'd define which extensions need conversion here, e.g., anything not SVS/NDPI
        if (
            not OpenSlide.detect_format(original_path) and
            original_path.lower().endswith(('.jpg', '.jpeg', '.png', '.tif', '.tiff')) # Include TIFF if you want to ensure it's pyramidal
        ):
            if pyvips:
                converted_path = convert_to_deepzoom_tiff(original_path)
                if converted_path:
                    current_slide_path = converted_path
                else:
                    abort(500, description="Image conversion failed.") # Or handle gracefully
            else:
                # If pyvips is not installed, but it's a non-OpenSlide format, abort or show message
                abort(501, description="PyVips not installed. Cannot open non-native deep zoom formats.")


        try:
            # Now, OpenSlide opens either the original or the converted file
            osr = app.cache.get(current_slide_path)
            osr.filename = os.path.basename(original_path) # Keep original filename for display
            return osr
        except OpenSlideError as e:
            print(f"OpenSlideError for {current_slide_path}: {e}")
            abort(404) # Still abort if OpenSlide itself fails (e.g., corrupted file)
        except Exception as e:
            print(f"An unexpected error occurred in get_slide: {e}")
            abort(500)

    # ... (rest of the create_app function) ...

    return app

# Add a cleanup at the end of your script or in your deployment process
# For simple scripts, you might add:
import atexit
atexit.register(lambda: shutil.rmtree(TEMP_SVS_DIR, ignore_errors=True))
# Or, if you run Flask in debug mode, it might restart the process, so a cron job for cleanup
# or a more sophisticated temporary file management system might be needed for production.

###########Conversion SVS Ends#############



import PIL.Image

if os.name == 'nt':
    _dll_path = os.getenv('OPENSLIDE_PATH')
    if _dll_path is not None:
        with os.add_dll_directory(_dll_path):
            import openslide
    else:
        import openslide
else:
    import openslide

from openslide import OpenSlide, OpenSlideCache, OpenSlideError, OpenSlideVersionError
from openslide.deepzoom import DeepZoomGenerator

# Optimized sRGB v2 profile, CC0-1.0 license
# https://github.com/saucecontrol/Compact-ICC-Profiles/blob/bdd84663/profiles/sRGB-v2-micro.icc
# ImageCms.createProfile() generates a v4 profile and Firefox has problems
# with those: https://littlecms.com/blog/2020/09/09/browser-check/
SRGB_PROFILE_BYTES = zlib.decompress(
    base64.b64decode(
        'eNpjYGA8kZOcW8wkwMCQm1dSFOTupBARGaXA/oiBmUGEgZOBj0E2Mbm4wDfYLYQBCIoT'
        'y4uTS4pyGFDAt2sMjCD6sm5GYl7K3IkMtg4NG2wdSnQa5y1V6mPADzhTUouTgfQHII5P'
        'LigqYWBg5AGyecpLCkBsCSBbpAjoKCBbB8ROh7AdQOwkCDsErCYkyBnIzgCyE9KR2ElI'
        'bKhdIMBaCvQsskNKUitKQLSzswEDKAwgop9DwH5jFDuJEMtfwMBg8YmBgbkfIZY0jYFh'
        'eycDg8QthJgKUB1/KwPDtiPJpUVlUGu0gLiG4QfjHKZS5maWk2x+HEJcEjxJfF8Ez4t8'
        'k8iS0VNwVlmjmaVXZ/zacrP9NbdwX7OQshjxFNmcttKwut4OnUlmc1Yv79l0e9/MU8ev'
        'pz4p//jz/38AR4Nk5Q=='
    )
)
SRGB_PROFILE = ImageCms.getOpenProfile(BytesIO(SRGB_PROFILE_BYTES))


import PIL.Image
import openslide # Ensure openslide is imported before create_app is defined

if os.name == 'nt':
    _dll_path = os.getenv('OPENSLIDE_PATH')
    if _dll_path is not None:
        with os.add_dll_directory(_dll_path):
            import openslide
    else:
        import openslide
else:
    import openslide

from openslide import OpenSlide, OpenSlideCache, OpenSlideError, OpenSlideVersionError
from openslide.deepzoom import DeepZoomGenerator


def create_app(config=None, config_file=None):
    # Create and configure app
    app = Flask(__name__)
    app.config.from_mapping(
        SLIDE_DIR='.',
        SLIDE_CACHE_SIZE=10,
        SLIDE_TILE_CACHE_MB=128,
        DEEPZOOM_FORMAT='jpeg',
        DEEPZOOM_TILE_SIZE=254,
        DEEPZOOM_OVERLAP=1,
        DEEPZOOM_LIMIT_BOUNDS=True,
        DEEPZOOM_TILE_QUALITY=75,
        DEEPZOOM_COLOR_MODE='default',
    )
    app.config.from_envvar('DEEPZOOM_MULTISERVER_SETTINGS', silent=True)
    if config_file is not None:
        app.config.from_pyfile(config_file)
    if config is not None:
        app.config.from_mapping(config)

    # Set up cache
    app.basedir = os.path.abspath(app.config['SLIDE_DIR'])
    config_map = {
        'DEEPZOOM_TILE_SIZE': 'tile_size',
        'DEEPZOOM_OVERLAP': 'overlap',
        'DEEPZOOM_LIMIT_BOUNDS': 'limit_bounds',
    }
    opts = {v: app.config[k] for k, v in config_map.items()}
    app.cache = _SlideCache(
        app.config['SLIDE_CACHE_SIZE'],
        app.config['SLIDE_TILE_CACHE_MB'],
        opts,
        app.config['DEEPZOOM_COLOR_MODE'],
    )

    # Helper functions
    def get_slide(path):
        print(f"DEBUG: get_slide called for path: {path}")
        original_path = os.path.abspath(os.path.join(app.basedir, path))
        print(f"DEBUG: Resolved original_path: {original_path}")

        if not original_path.startswith(app.basedir + os.path.sep):
            print(f"DEBUG: Aborting 404 - Directory traversal attempt: {original_path}")
            abort(404)
        if not os.path.exists(original_path):
            print(f"DEBUG: Aborting 404 - Original file not found: {original_path}")
            abort(404)

        current_slide_path = original_path

        is_open_slide_native = False
        try:
            # Attempt to detect with OpenSlide first to avoid unnecessary conversion
            if openslide.OpenSlide.detect_format(original_path):
                is_open_slide_native = True
                print(f"DEBUG: OpenSlide detected native format for {original_path}")
        except Exception as e:
            # OpenSlide.detect_format might raise an error for malformed files even if not its format
            print(f"DEBUG: OpenSlide.detect_format failed for {original_path}: {e}")

        # If not natively supported by OpenSlide, and is a convertable type
        if (not is_open_slide_native and
            original_path.lower().endswith(('.jpg', '.jpeg', '.png', '.tif', '.tiff'))): # Include TIFF if you want to ensure it's pyramidal
            print(f"DEBUG: File {original_path} is a candidate for VIPS conversion.")
            if pyvips:
                converted_path = convert_to_deepzoom_tiff(original_path)
                if converted_path and os.path.exists(converted_path): # Check if conversion returned a path AND the file exists
                    current_slide_path = converted_path
                    print(f"DEBUG: Using converted file for OpenSlide: {current_slide_path}")
                else:
                    print(f"ERROR: Conversion returned no path or file does not exist: {converted_path}")
                    abort(500, description="Image conversion failed or converted file not found.")
            else:
                print("ERROR: PyVips not installed. Cannot open non-native deep zoom formats.")
                abort(501, description="PyVips not installed. Cannot open non-native deep zoom formats.")

        try:
            print(f"DEBUG: Attempting to open slide with OpenSlide: {current_slide_path}")
            osr = app.cache.get(current_slide_path)
            osr.filename = os.path.basename(original_path) # Keep original filename for display
            print(f"DEBUG: OpenSlide successfully opened: {current_slide_path}")
            return osr
        except OpenSlideError as e:
            print(f"ERROR: OpenSlideError when opening {current_slide_path}: {e}")
            abort(404, description=f"Slide processing failed: {e}") # Provide more info
        except Exception as e:
            print(f"ERROR: An unexpected error occurred in get_slide when processing {current_slide_path}: {e}")
            abort(500, description=f"Server error during slide processing: {e}")

    # Set up routes
    @app.route('/')
    def index():
        return render_template('files.html', root_dir=_Directory(app.basedir))

    @app.route('/<path:path>')
    def slide(path):
        slide = get_slide(path)
        slide_url = url_for('dzi', path=path)
        return render_template(
            'slide-fullpage.html',
            slide_url=slide_url,
            slide_filename=slide.filename,
            slide_mpp=slide.mpp,
        )

    @app.route('/<path:path>.dzi')
    def dzi(path):
        slide = get_slide(path)
        format = app.config['DEEPZOOM_FORMAT']
        resp = make_response(slide.get_dzi(format))
        resp.mimetype = 'application/xml'
        return resp

    @app.route('/<path:path>_files/<int:level>/<int:col>_<int:row>.<format>')
    def tile(path, level, col, row, format):
        slide = get_slide(path)
        format = format.lower()

        if format != 'jpeg' and format != 'png':
            # Not supported by Deep Zoom
            abort(404)

        try:
            tile = slide.get_tile(level, (col, row))
        except ValueError:
            # Invalid level or coordinates
            abort(404)
        slide.transform(tile)
        buf = BytesIO()
        tile.save(
            buf,
            format,
            quality=app.config['DEEPZOOM_TILE_QUALITY'],
            icc_profile=tile.info.get('icc_profile'),
        )
        resp = make_response(buf.getvalue())
        resp.mimetype = 'image/%s' % format
        return resp

    return app


class _SlideCache:
    def __init__(self, cache_size, tile_cache_mb, dz_opts, color_mode):
        self.cache_size = cache_size
        self.dz_opts = dz_opts
        self.color_mode = color_mode
        self._lock = Lock()
        self._cache = OrderedDict()
        # Share a single tile cache among all slide handles, if supported
        try:
            self._tile_cache = OpenSlideCache(tile_cache_mb * 1024 * 1024)
        except OpenSlideVersionError:
            self._tile_cache = None

    def get(self, path):
        with self._lock:
            if path in self._cache:
                # Move to end of LRU
                slide = self._cache.pop(path)
                self._cache[path] = slide
                return slide

        osr = OpenSlide(path)
        if self._tile_cache is not None:
            osr.set_cache(self._tile_cache)
        slide = DeepZoomGenerator(osr, **self.dz_opts)
        try:
            mpp_x = osr.properties[openslide.PROPERTY_NAME_MPP_X]
            mpp_y = osr.properties[openslide.PROPERTY_NAME_MPP_Y]
            slide.mpp = (float(mpp_x) + float(mpp_y)) / 2
        except (KeyError, ValueError):
            slide.mpp = 0
        slide.transform = self._get_transform(osr)

        with self._lock:
            if path not in self._cache:
                if len(self._cache) == self.cache_size:
                    self._cache.popitem(last=False)
                self._cache[path] = slide
        return slide

    def _get_transform(self, image):
        if image.color_profile is None:
            return lambda img: None
        mode = self.color_mode
        if mode == 'ignore':
            # drop ICC profile from tiles
            return lambda img: img.info.pop('icc_profile')
        elif mode == 'embed':
            # embed ICC profile in tiles
            return lambda img: None
        elif mode == 'default':
            intent = ImageCms.getDefaultIntent(image.color_profile)
        elif mode == 'absolute-colorimetric':
            intent = ImageCms.Intent.ABSOLUTE_COLORIMETRIC
        elif mode == 'relative-colorimetric':
            intent = ImageCms.Intent.RELATIVE_COLORIMETRIC
        elif mode == 'perceptual':
            intent = ImageCms.Intent.PERCEPTUAL
        elif mode == 'saturation':
            intent = ImageCms.Intent.SATURATION
        else:
            raise ValueError(f'Unknown color mode {mode}')
        transform = ImageCms.buildTransform(
            image.color_profile,
            SRGB_PROFILE,
            'RGB',
            'RGB',
            intent,
            0,
        )

        def xfrm(img):
            ImageCms.applyTransform(img, transform, True)
            # Some browsers assume we intend the display's color space if we
            # don't embed the profile.  Pillow's serialization is larger, so
            # use ours.
            img.info['icc_profile'] = SRGB_PROFILE_BYTES

        return xfrm


class _Directory:
    def __init__(self, basedir, relpath=''):
        self.name = os.path.basename(relpath)
        self.children = []
        for name in sorted(os.listdir(os.path.join(basedir, relpath))):
            cur_relpath = os.path.join(relpath, name)
            cur_path = os.path.join(basedir, cur_relpath)
            if os.path.isdir(cur_path):
                cur_dir = _Directory(basedir, cur_relpath)
                if cur_dir.children:
                    self.children.append(cur_dir)
            # Updated condition to include .jpg, .jpeg, .png
            elif (OpenSlide.detect_format(cur_path) or 
                  name.lower().endswith(('.tiff', '.jpg', '.jpeg', '.png', '.dcm'))):
                self.children.append(_SlideFile(cur_relpath))

class _SlideFile:
    def __init__(self, relpath):
        self.name = os.path.basename(relpath)
        self.url_path = relpath


if __name__ == '__main__':
    parser = ArgumentParser(usage='%(prog)s [options] [SLIDE-DIRECTORY]')
    parser.add_argument(
        '-B',
        '--ignore-bounds',
        dest='DEEPZOOM_LIMIT_BOUNDS',
        default=True,
        action='store_false',
        help='display entire scan area',
    )
    parser.add_argument(
        '--color-mode',
        dest='DEEPZOOM_COLOR_MODE',
        choices=[
            'default',
            'absolute-colorimetric',
            'perceptual',
            'relative-colorimetric',
            'saturation',
            'embed',
            'ignore',
        ],
        default='default',
        help=(
            'convert tiles to sRGB using default rendering intent of ICC '
            'profile, or specified rendering intent; or embed original '
            'ICC profile; or ignore ICC profile (compat) [default]'
        ),
    )
    parser.add_argument(
        '-c', '--config', metavar='FILE', dest='config', help='config file'
    )
    parser.add_argument(
        '-d',
        '--debug',
        dest='DEBUG',
        action='store_true',
        help='run in debugging mode (insecure)',
    )
    parser.add_argument(
        '-e',
        '--overlap',
        metavar='PIXELS',
        dest='DEEPZOOM_OVERLAP',
        type=int,
        help='overlap of adjacent tiles [1]',
    )
    parser.add_argument(
        '-f',
        '--format',
        metavar='{jpeg|png}',
        dest='DEEPZOOM_FORMAT',
        help='image format for tiles [jpeg]',
    )
    parser.add_argument(
        '-l',
        '--listen',
        metavar='ADDRESS',
        dest='host',
        default='127.0.0.1',
        help='address to listen on [127.0.0.1]',
    )
    parser.add_argument(
        '-p',
        '--port',
        metavar='PORT',
        dest='port',
        type=int,
        default=5000,
        help='port to listen on [5000]',
    )
    parser.add_argument(
        '-Q',
        '--quality',
        metavar='QUALITY',
        dest='DEEPZOOM_TILE_QUALITY',
        type=int,
        help='JPEG compression quality [75]',
    )
    parser.add_argument(
        '-s',
        '--size',
        metavar='PIXELS',
        dest='DEEPZOOM_TILE_SIZE',
        type=int,
        help='tile size [254]',
    )
    parser.add_argument(
        'SLIDE_DIR',
        metavar='SLIDE-DIRECTORY',
        nargs='?',
        help='slide directory',
    )

    args = parser.parse_args()
    config = {}
    config_file = args.config
    # Set only those settings specified on the command line
    for k in dir(args):
        v = getattr(args, k)
        if not k.startswith('_') and v is not None:
            config[k] = v
    app = create_app(config, config_file)

    #app.run(host=args.host, port=args.port, threaded=True)
    app.run(host=args.host, port=args.port, debug=True, threaded=True)
