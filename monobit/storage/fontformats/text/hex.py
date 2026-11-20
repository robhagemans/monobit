"""
monobit.storage.fontformats.text.hex - Unifont Hex format

(c) 2019--2026 Rob Hagemans
licence: https://opensource.org/licenses/MIT
"""

# HEX format documentation
# http://czyborra.com/unifont/

import logging
import string

from monobit.storage import loaders, savers
from monobit.base import Coord, FileFormatError, UnsupportedError
from monobit.core import Font, Glyph

from .draw import load_draw, DrawGlyph, DrawComment, Empty, NonEmptyBlock
from monobit.storage.utils.limitations import ensure_single, ensure_levels


@loaders.register(
    name='unifont',
    patterns=('*.hex',),
    text=True,
)
def load_hex(instream):
    """Load multi-cell font from Unifont .HEX file."""
    return _load_hex(instream)


@savers.register(linked=load_hex)
def save_hex(fonts, outstream, extended:bool=False, unicode_sequences:bool=False):
    """
    Save multi-cell font to Unifont .HEX file.

    extended: allow 8xN multi-cell fonts
    unicode_sequences: allow unicode sequences
    """
    font = _validate(fonts)
    fits = _fit_func(extended, unicode_sequences)
    _save_hex(font, outstream.text, fits)


# loader

def _load_hex(instream):
    """Load 8x16 multi-cell font from Unifont .HEX file."""
    HexGlyph.width = None
    HexGlyph.height = None
    return load_draw(
        instream.text, blocktypes=(HexGlyph, HexComment, Empty), unicode=True
    )


class HexComment(DrawComment):
    """Comment or FreeBSD vtfontcvt .hex cell-size definition"""

    # this is a bit hacky - upon parsing the comment, if Width or Height lines
    # are encountered, this sets the width and height as class-level properties
    # in HexGlyph, so that they apply to any glyphs read afterwards

    def get_value(self):
        filtered_lines = []
        for line in self.lines:
            quantity, _, value = line.partition(':')
            if quantity == '# Width' and value:
                try:
                    HexGlyph.width = int(value)
                except ValueError:
                    pass
            elif quantity == '# Height' and value:
                try:
                    HexGlyph.height = int(value)
                except ValueError:
                    pass
            else:
                filtered_lines.append(line)
        self.lines = filtered_lines
        return super().get_value()


class HexGlyph(DrawGlyph):

    width = None
    height = None

    def ends(self, line):
        # single line per glyph
        return True

    def get_value(self):
        key, _, value =  self.lines[0].partition(':')
        value = value.strip()
        num_bytes = len(value) // 2
        # check if the width and height have been set (by HexComment.get_value)
        if self.width is None and self.height is None:
            # use PC-BASIC's backward-compatible cell-size guessing heuristic
            if num_bytes < 32:
                width, height = 8, num_bytes
            else:
                width, height = 16, num_bytes // 2
        else:
            height = self.height or 16
            width = self.width or 8
        return Glyph.from_hex(
            value, width, height,
            labels=(self.convert_key(key),),
        )


# saver

def _validate(fonts):
    """Check if font fits in file format."""
    font = ensure_single(fonts)
    font = ensure_levels(font, 2)
    if font.spacing not in ('character-cell', 'multi-cell'):
        raise UnsupportedError(
            'This format only supports character-cell or multi-cell fonts.'
        )
    # fill out character cell including shifts, bearings and line height
    font = font.equalise_horizontal()
    return font


def _save_hex(font, outstream, fits):
    """Save 8x16 multi-cell font to Unifont or extended .HEX file."""
    # global comment
    if font.get_comment():
        outstream.write(_format_comment(font.get_comment(), comm_char='#') + '\n\n')
    # cell-size markers, as understood by vtfontcvt
    # these must precede the glyph definitions
    width, height = font.cell_size
    if (width, height) != (8, 16):
        outstream.write(f'# Height: {height}')
        outstream.write(f'# Width: {width}\n')
    # ensure unicode labels exist if encoding is defined
    font = font.label()
    # glyphs
    for glyph in font.glyphs:
        if not glyph.char:
            logging.warning('Skipping glyph without character label: %s', glyph.as_hex())
        elif not fits(glyph):
            logging.warning('Skipping %s: %s', glyph.char, glyph.as_hex())
        else:
            outstream.write(_format_glyph(glyph))


def _fit_func(extended, unicode_sequences):
    """Check if glyph fits in Unifont Hex format."""

    def _fits(glyph):
        fits = True
        if not extended:
            fits = fits and _check_8x16(glyph)
        if not unicode_sequences:
            fits = fits and _check_char(glyph)
        return fits

    def _check_char(glyph):
        if len(glyph.char) > 1:
            logging.warning('Hex format does not support multi-codepoint grapheme clusters.')
            return False
        return True

    def _check_8x16(glyph):
        if glyph.height != 16 or glyph.width not in (8, 16):
            logging.warning(
                'Hex format only supports 8x16 or 16x16 glyphs, '
                f'glyph {glyph.char} is {glyph.width}x{glyph.height}.'
            )
            return False
        return True

    return _fits

def _format_glyph(glyph):
    """Format glyph line for hex file."""
    return (
        # glyph comment
        ('' if not glyph.comment else '\n' + _format_comment(glyph.comment, comm_char='#') + '\n')
        + '{}:{}\n'.format(
            # label
            u','.join(f'{ord(_c):04X}' for _c in glyph.char),
            # hex code
            glyph.as_hex().upper()
        )
    )


def _format_comment(comment, comm_char):
    """Format a multiline comment."""
    return '\n'.join(f'{comm_char} {_line}' for _line in comment.splitlines())
