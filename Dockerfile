# Raspberry Pi 4 IoT lab kit emulator - container image
#   docker build -t rpi-lab-emulator .
#   docker run --rm -it -p 127.0.0.1:8765:8765 -v "$PWD:/work" rpi-lab-emulator run /work/my_program.py
# then open http://localhost:8765/
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    RPI_EMU_CONFIG_DIR=/config

WORKDIR /opt/rpi-lab-emulator
COPY pyproject.toml README.md requirements-labs.txt ./
COPY src ./src
COPY examples ./examples

RUN pip install . \
 && pip install --no-deps -r requirements-labs.txt \
 && useradd --create-home --uid 1000 student \
 && mkdir -p /config /work \
 && chown student:student /config /work

USER student
WORKDIR /work
VOLUME ["/config"]
EXPOSE 8765
# `docker stop` sends SIGTERM: rpi-emu turns it into KeyboardInterrupt in the student program
# (so its try/except/finally cleanup runs), then exits.

# The GUI must listen on all interfaces inside the container; publish it on 127.0.0.1 only
# (it has no authentication).
ENTRYPOINT ["rpi-emu", "--host", "0.0.0.0", "--no-browser"]
CMD ["gui"]
