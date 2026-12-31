from __future__ import annotations
import contextlib
import os
import tempfile

from yt_dlp.dependencies import protobug
from yt_dlp.extractor.youtube._proto.videostreaming import FormatId


@protobug.message
class SabrStateSegment:
    sequence_number: protobug.Int32 = protobug.field(1)
    start_time_ms: protobug.Int64 = protobug.field(2)
    duration_ms: protobug.Int64 = protobug.field(3)
    duration_estimated: protobug.Bool = protobug.field(4)
    content_length: protobug.Int64 = protobug.field(5)


@protobug.message
class SabrStateSequence:
    sequence_start_number: protobug.Int32 = protobug.field(1)
    sequence_content_length: protobug.Int64 = protobug.field(2)
    first_segments: list[SabrStateSegment] = protobug.field(3, default_factory=list)
    last_segments: list[SabrStateSegment] = protobug.field(4, default_factory=list)


@protobug.message
class SabrStateInitSegment:
    content_length: protobug.Int64 = protobug.field(2)


@protobug.message
class SabrState:
    format_id: FormatId = protobug.field(1)
    video_id: protobug.String = protobug.field(2)
    init_segment: SabrStateInitSegment | None = protobug.field(3, default=None)
    sequences: list[SabrStateSequence] = protobug.field(4, default_factory=list)
    broadcast_id: protobug.String | None = protobug.field(5, default=None)


class SabrStateFile:

    def __init__(self, format_filename, fd):
        self.filename = format_filename + '.state'
        self.fd = fd

    @property
    def exists(self):
        return os.path.isfile(self.filename)

    def retrieve(self):
        stream, self.filename = self.fd.sanitize_open(self.filename, 'rb')
        try:
            return self._deserialize(stream.read())
        finally:
            stream.close()

    def update(self, sabr_document):
        # Attempt to write progress document somewhat atomically to avoid corruption
        with tempfile.NamedTemporaryFile(
            'wb', delete=False, dir=os.path.dirname(self.filename),
                prefix=f'{os.path.basename(self.filename)}.') as tf:
            tf.write(self._serialize(sabr_document))
            tf.flush()
            os.fsync(tf.fileno())

        try:
            self.fd.try_rename(tf.name, self.filename)
        finally:
            if os.path.exists(tf.name):
                with contextlib.suppress(FileNotFoundError, OSError):
                    os.unlink(tf.name)

    def _serialize(self, sabr_document):
        return protobug.dumps(sabr_document)

    def _deserialize(self, data):
        return protobug.loads(data, SabrState)

    def remove(self):
        self.fd.try_remove(self.filename)
