# Vendored third-party drivers

`waveshare_OLED/` contains the Waveshare driver for the 0.95" RGB OLED (SSD1331),
`OLED_0in95_rgb.py` and `config.py`, from Waveshare's demo package for its OLED modules
(`RaspberryPi/python/lib/waveshare_OLED`). It is not on PyPI.

Source: the files were copied unchanged from a public GitHub repository that redistributes
Waveshare's demo files (`zphilip/ClawBoard`, `lib/waveshare_OLED/`), because Waveshare's own
download is an archive on their wiki. Their headers name the Waveshare team as author.

The files carry Waveshare's MIT-style permission notice in their headers (copyright
Waveshare team), which is kept as required. The emulator does not modify them.

Note: `config.RaspberryPi` defaults to `spi=spidev.SpiDev(0,0), rst=27, dc=25`. On the lab
kit the OLED is on SPI1 CE2 with D/C = GPIO7 and RES = GPIO24, so lab programs create the
display as `OLED_0in95_rgb(spi=spidev.SpiDev(1, 2), rst=24, dc=7)`.
