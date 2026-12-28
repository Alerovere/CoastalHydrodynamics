# XBeach Setup web app (linux/amd64 and linux/arm64).
# The geospatial wheels (rasterio, pyproj, shapely, pyogrio) bundle GDAL/PROJ/GEOS,
# but rasterio still needs libexpat from the system, which the slim image lacks.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg \
    PYTHONPATH=/app \
    XBSETUP_WORKSPACE=/workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# Default unprivileged user; /workspace is where every step writes its exports.
# At start-up docker-entrypoint.sh switches to the owner of the mounted /workspace.
RUN useradd --create-home --uid 1000 xbsetup \
    && mkdir -p /workspace \
    && chown xbsetup:xbsetup /workspace \
    && command -v setpriv

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
# Fail the build, not the web page, if a compiled dependency cannot load.
RUN python -c "import numpy, scipy, rasterio, pyproj, shapely, geopandas, pyogrio, netCDF4, xarray, matplotlib, ipyleaflet, voila"

# Host file permissions are copied as they are (they can be owner-only on macOS),
# so give the files to the app user and make them world-readable.
COPY --chown=xbsetup:xbsetup xbsetup ./xbsetup
COPY --chown=xbsetup:xbsetup examples ./examples
COPY --chown=xbsetup:xbsetup app.ipynb ./
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod -R a+rX /app && chmod 755 /usr/local/bin/docker-entrypoint.sh

EXPOSE 8866
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
# Tracebacks are shown in the page: the app is published on 127.0.0.1 only (see docker-compose.yml).
CMD ["voila", "app.ipynb", "--no-browser", "--port=8866", "--Voila.ip=0.0.0.0", "--theme=light", \
     "--show_tracebacks=True"]
