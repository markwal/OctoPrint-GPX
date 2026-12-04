# coding=utf-8
import os
import sys
import setuptools

########################################################################################################################

plugin_identifier = "GPX"
plugin_package = "octoprint_%s" % plugin_identifier
plugin_ext_sources = [
	'GPX/src/pymodule/gpxmodule.c',
	'GPX/src/shared/machine_config.c',
	'GPX/src/shared/opt.c',
	'GPX/src/gpx/vector.c',
	'GPX/src/gpx/gpx.c',
	'GPX/src/gpx/gpx-main.c',
	'GPX/src/gpx/gpxresp.c',
	]

if sys.platform == 'win32':
	plugin_ext_sources.append('GPX/src/gpx/winsio.c')


########################################################################################################################

def params():
	# we only have our plugin package to install
	packages = [plugin_package]

	# If you have any package data that needs to be accessible on the file system, such as templates or static assets
	# this plugin is not zip_safe.
	zip_safe = False

	ext_modules = [
		setuptools.Extension('gcodex3g',
		sources = plugin_ext_sources,
		extra_compile_args = ['-DGPX_VERSION="\\"OctoPrint\\""', '-DSERIAL_SUPPORT', '-fvisibility=hidden', '-IGPX/build/src/shared', '-IGPX/src/shared', '-IGPX/src/gpx'],
		extra_link_args = ['-fvisibility=hidden'])
		]

	return locals()

os.environ['LANG'] = 'C'
setuptools.setup(**params())
