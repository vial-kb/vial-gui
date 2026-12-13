### vial-gui

# Docs and getting started

Vial is an open-source cross-platform (Windows, Linux and Mac) GUI and a QMK fork for configuring your keyboard in real time.

This fork of Vial GUI adds support for G-LRA k16_n3 which is a 16 key 3 rotary encoder macropad from aliexpress and serves as an alternative to the vendor's web configurator.

If your preferred physical orientation for the macropad diverges from the displayed layout there is the added ability to Vial GUI to allow you to rotate the keymap layout clockwise or counter-clockwise by 90 degrees for ease of remapping.

<img width="1334" height="1055" alt="G-LRA k16_n3 macropad" src="https://github.com/user-attachments/assets/93a6baeb-aae2-4aa5-b778-033f91bf7527" />


---


#### Releases

For Windows: visit https://github.com/10zindraws/vial-gui/releases to download a portable release of Vial.

#### Development

Python 3.6 is recommended (3.6 is the latest version that is officially supported by `fbs`).

Install dependencies:

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

To launch the application afterwards:

```
source venv/bin/activate
fbs run
```
