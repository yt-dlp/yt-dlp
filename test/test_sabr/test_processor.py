import dataclasses
import io

import pytest

from yt_dlp.extractor.youtube._streaming.sabr.exceptions import (
    SabrStreamError,
    MediaSegmentMismatchError,
    UnexpectedConsumedMediaSegment,
)
from yt_dlp.extractor.youtube._streaming.sabr.part import (
    PoTokenStatusSabrPart,
    FormatInitializedSabrPart,
    MediaSeekSabrPart,
    MediaSegmentInitSabrPart,
    MediaSegmentDataSabrPart,
    MediaSegmentEndSabrPart,
)

from yt_dlp.extractor.youtube._streaming.sabr.processor import (
    SabrProcessor,
    ProcessStreamProtectionStatusResult,
    ProcessFormatInitializationMetadataResult,
    ProcessLiveMetadataResult,
    ProcessSabrSeekResult,
    ProcessMediaHeaderResult,
    ProcessMediaResult,
    ProcessMediaEndResult,
    build_vpabr_request,
)
from yt_dlp.extractor.youtube._streaming.sabr.models import (
    AudioSelector,
    VideoSelector,
    CaptionSelector,
    InitializedFormat,
    Segment,
    ConsumedRange,
    PoTokenStatus,
    BroadcastState,
)
from yt_dlp.extractor.youtube._proto.videostreaming import (
    AdState,
    FormatId,
    StreamProtectionStatus,
    FormatInitializationMetadata,
    LiveMetadata,
    SabrContextUpdate,
    SabrContextSendingPolicy,
    SabrSeek,
    MediaHeader,
    TimeRange,
    MediaCapabilities,
    VideoFormatCapability,
)
from yt_dlp.extractor.youtube._proto.videostreaming.cuepoint_list import (
    Cuepoint,
    CuepointEvent,
    CuepointInfo,
    CuepointList,
    CuepointType,
    TrackType,
)
from yt_dlp.extractor.youtube._proto.innertube import (
    NextRequestPolicy,
    CompressionAlgorithm,
    ClientName,
    ClientInfo,
)


@pytest.fixture
def base_args(logger, client_info):
    return {
        'logger': logger,
        'client_info': client_info,
        'video_playback_ustreamer_config': 'dGVzdA==',
    }


example_video_id = 'example_video_id'


def make_selector(selector_type, *, discard_media=False, format_ids=None):
    if selector_type == 'audio':
        return AudioSelector(
            display_name='audio',
            format_ids=format_ids if format_ids is not None else [FormatId(itag=140)],
            discard_media=discard_media)
    elif selector_type == 'video':
        return VideoSelector(
            display_name='video',
            format_ids=format_ids if format_ids is not None else [FormatId(itag=248)],
            discard_media=discard_media)
    elif selector_type == 'caption':
        return CaptionSelector(
            display_name='caption',
            format_ids=format_ids if format_ids is not None else [FormatId(itag=386)],
            discard_media=discard_media)
    raise ValueError(f'Unknown selector_type: {selector_type}')


def selector_factory(selector_type, *, discard_media=False, format_ids=None):
    def factory():
        return make_selector(selector_type, discard_media=discard_media, format_ids=format_ids)
    return factory


def make_format_im(selector=None, video_id=None):
    return FormatInitializationMetadata(
        video_id=video_id or example_video_id,
        format_id=selector.format_ids[0] if selector else FormatId(itag=140),
        end_time_ms=10000,
        total_segments=5,
        mime_type=(selector.mime_prefix + '/mp4') if selector else 'audio/mp4',
        duration_ticks=10000,
        duration_timescale=1000)


def make_init_header(selector=None, video_id=None):
    return MediaHeader(
        video_id=video_id or example_video_id,
        format_id=selector.format_ids[0] if selector else FormatId(itag=140),
        header_id=0,
        is_init_segment=True,
        start_data_range=0,
        content_length=501)


def make_media_header(selector=None, video_id=None, sequence_no=None, header_id=0):
    return MediaHeader(
        video_id=video_id or example_video_id,
        format_id=selector.format_ids[0] if selector else FormatId(itag=140),
        header_id=header_id,
        start_data_range=502,
        content_length=10000,
        sequence_number=sequence_no,
        is_init_segment=False,
        duration_ms=2300,
        start_ms=0)


def make_cuepoint_info(
    identifier: str = 'test_identifier',
    event: CuepointEvent = CuepointEvent.START,
    track_type: TrackType = TrackType.AUDIO,
    *,
    cuepoint=None,
    duration_ms=None,
    start_time_ms=None,
):
    time_range = None
    if start_time_ms is not None:
        time_range = TimeRange(start_ticks=start_time_ms, timescale=1000)
    return CuepointInfo(
        cuepoint=cuepoint if cuepoint is not None else Cuepoint(
            type=CuepointType.AD,
            event=event,
            identifier=identifier,
            total_duration_sec=duration_ms // 1000 if duration_ms else None),
        track_type=track_type,
        time_range=time_range)


class TestBuildVpabrRequest:
    def test_decodes_unpadded_base64url(self, base_args):
        # Note: YouTube currently returns correctly padded base64url.
        # This is just in case they ever return unpadded base64url in the future.
        processor = SabrProcessor(**base_args, po_token='dG9rZW4')
        processor.video_playback_ustreamer_config = 'dGVzdA'

        request = build_vpabr_request(processor)

        assert request.video_playback_ustreamer_config == b'test'
        assert request.streamer_context.po_token == b'token'


class TestSabrProcessorInitialization:
    @pytest.mark.parametrize(
        'audio_sel,video_sel,caption_sel,expected_bitfield',
        [
            # audio+video
            (selector_factory('audio'), selector_factory('video'), None, 0),
            # audio+video+caption(discard)
            (
                selector_factory('audio'),
                selector_factory('video'),
                selector_factory('caption', discard_media=True),
                0,
            ),
            # audio only
            (selector_factory('audio'), None, None, 1),
            # audio only (video+caption manual discard)
            (
                selector_factory('audio'),
                selector_factory('video', discard_media=True),
                selector_factory('caption', discard_media=True),
                1,
            ),
            # audio+video+caption
            (
                selector_factory('audio'),
                selector_factory('video'),
                selector_factory('caption'),
                7,
            ),
            # video only
            (None, selector_factory('video'), None, 0),
            # video only (audio+caption manual discard)
            (
                selector_factory('audio', discard_media=True),
                selector_factory('video'),
                selector_factory('caption', discard_media=True),
                0,
            ),
            # caption only
            (None, None, selector_factory('caption'), 7),
            # caption only (audio+video manual discard)
            (
                selector_factory('audio', discard_media=True),
                selector_factory('video', discard_media=True),
                selector_factory('caption'),
                7,
            ),
        ],
    )
    def test_client_abr_state_bitfield(
        self, base_args, audio_sel, video_sel, caption_sel, expected_bitfield,
    ):
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_sel() if audio_sel else None,
            video_selection=video_sel() if video_sel else None,
            caption_selection=caption_sel() if caption_sel else None)
        assert processor.client_abr_state.enabled_track_types_bitfield == expected_bitfield

    @pytest.mark.parametrize(
        'audio_sel,video_sel,caption_sel,expected_audio_ids,expected_video_ids,expected_caption_ids',
        [
            # audio+video
            (
                selector_factory('audio'), selector_factory('video'), None,
                [FormatId(itag=140)], [FormatId(itag=248)], [],
            ),
            # audio only
            (
                selector_factory('audio'), None, None,
                [FormatId(itag=140)], [], [],
            ),
            # video only
            (
                None, selector_factory('video'), None,
                [], [FormatId(itag=248)], [],
            ),
            # caption only
            (
                None, None, selector_factory('caption'),
                [], [], [FormatId(itag=386)],
            ),
            # audio+video+caption
            (
                selector_factory('audio'), selector_factory('video'), selector_factory('caption'),
                [FormatId(itag=140)], [FormatId(itag=248)], [FormatId(itag=386)],
            ),
            # multiple ids
            (
                selector_factory('audio', format_ids=[FormatId(itag=140), FormatId(itag=141)]),
                selector_factory('video', format_ids=[FormatId(itag=248), FormatId(itag=249)]),
                selector_factory('caption', format_ids=[FormatId(itag=386), FormatId(itag=387)]),
                [FormatId(itag=140), FormatId(itag=141)],
                [FormatId(itag=248), FormatId(itag=249)],
                [FormatId(itag=386), FormatId(itag=387)],
            ),
        ])
    def test_selected_format_ids(
        self, base_args, audio_sel, video_sel, caption_sel,
        expected_audio_ids, expected_video_ids, expected_caption_ids,
    ):
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_sel() if audio_sel else None,
            video_selection=video_sel() if video_sel else None,
            caption_selection=caption_sel() if caption_sel else None)
        assert processor.preferred_audio_format_ids == expected_audio_ids
        assert processor.preferred_video_format_ids == expected_video_ids
        assert processor.preferred_caption_format_ids == expected_caption_ids

    @pytest.mark.parametrize(
        'start_time_ms,expected',
        [
            (None, 0),
            (0, 0),
            (12345, 12345),
        ],
    )
    def test_start_time_ms_initialization(self, base_args, start_time_ms, expected):
        processor = SabrProcessor(**base_args, start_time_ms=start_time_ms)
        assert processor.start_time_ms == expected
        assert processor.client_abr_state.player_time_ms == expected

    @pytest.mark.parametrize('invalid_start_time_ms', [-1, -100])
    def test_start_time_ms_invalid(self, base_args, invalid_start_time_ms):
        with pytest.raises(ValueError, match='start_time_ms must be greater than or equal to 0'):
            SabrProcessor(
                **base_args,
                audio_selection=selector_factory('audio')(),
                video_selection=selector_factory('video')(),
                caption_selection=None,
                start_time_ms=invalid_start_time_ms)

    def test_client_abr_state_defaults(self, base_args):
        processor = SabrProcessor(**base_args)
        # Must be enabled to allow DRC formats to be streamed
        assert processor.client_abr_state.drc_enabled is True

        # Voice boost should be enabled by default
        assert processor.client_abr_state.enable_voice_boost is True

    @pytest.mark.parametrize('client_name', [
        client_name for client_name in ClientName
        if client_name not in (ClientName.ANDROID, ClientName.IOS, ClientName.ANDROID_VR, ClientName.VISIONOS)
    ])
    def test_cabr_state_not_set_media_capabilities(self, base_args, client_name):
        # Should not set media_capabilities in client_abr_state for non-android/ios clients'
        base_args.pop('client_info', None)
        processor = SabrProcessor(
            **base_args, client_info=ClientInfo(client_name=client_name))
        assert processor.client_abr_state.media_capabilities is None

    @pytest.mark.parametrize('client_name', [
        ClientName.ANDROID, ClientName.IOS, ClientName.ANDROID_VR, ClientName.VISIONOS,
    ])
    @pytest.mark.parametrize('hdr_enabled', [
        True, False,
    ], ids=['hdr_enabled', 'hdr_disabled'])
    def test_cabr_state_set_media_capabilities(self, base_args, client_name, hdr_enabled):
        # Should set media_capabilities in client_abr_state for android/ios clients when prefer_hdr is False
        base_args.pop('client_info', None)
        processor = SabrProcessor(
            **base_args,
            video_selection=VideoSelector(prefer_hdr=hdr_enabled, display_name='non-hdr-video'),
            client_info=ClientInfo(client_name=client_name),
        )

        expected_media_capabilities = MediaCapabilities(
            audio_format_capabilities=[], hdr_mode_bitmask=0 if not hdr_enabled else 3,
            video_format_capabilities=[
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.UNKNOWN_CODEC, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.H263, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.H264, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.VP8, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.VP9, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.H262, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.VP6, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.MPEG4, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.AV1, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.H265, efficient=True, is_10_bit_supported=True),
                VideoFormatCapability(video_codec=VideoFormatCapability.VideoCodec.FLV1, efficient=True, is_10_bit_supported=True)])

        assert processor.client_abr_state.media_capabilities == expected_media_capabilities

    def test_override_defaults(self, base_args):
        processor = SabrProcessor(
            **base_args,
            broadcast_segment_target_duration_sec=8,
            broadcast_segment_target_duration_tolerance_ms=42,
            start_time_ms=123,
            post_live=True,
        )
        assert processor.broadcast_segment_target_duration_sec == 8
        assert processor.broadcast_segment_target_duration_tolerance_ms == 42
        assert processor.start_time_ms == 123
        assert processor.post_live is True


class TestStreamProtectionStatus:

    @pytest.mark.parametrize(
        'sps,po_token,expected_status',
        [
            (StreamProtectionStatus.Status.OK, None, PoTokenStatus.NOT_REQUIRED),
            (StreamProtectionStatus.Status.OK, 'valid_token', PoTokenStatus.OK),
            (StreamProtectionStatus.Status.ATTESTATION_PENDING, None, PoTokenStatus.PENDING_MISSING),
            (StreamProtectionStatus.Status.ATTESTATION_PENDING, 'valid_token', PoTokenStatus.PENDING),
            (StreamProtectionStatus.Status.ATTESTATION_REQUIRED, None, PoTokenStatus.MISSING),
            (StreamProtectionStatus.Status.ATTESTATION_REQUIRED, 'valid_token', PoTokenStatus.INVALID),
        ],
    )
    def test_stream_protection_status_part(self, base_args, sps, po_token, expected_status):
        processor = SabrProcessor(**base_args, po_token=po_token)
        part = StreamProtectionStatus(status=sps)

        result = processor.process_stream_protection_status(part)
        assert isinstance(result, ProcessStreamProtectionStatusResult)
        assert isinstance(result.sabr_part, PoTokenStatusSabrPart)
        assert result.sabr_part.status == expected_status
        assert processor.stream_protection_status == sps

    def test_no_stream_protection_status(self, logger, base_args):
        processor = SabrProcessor(**base_args, po_token='valid_token')
        part = StreamProtectionStatus(status=None)

        result = processor.process_stream_protection_status(part)
        assert isinstance(result, ProcessStreamProtectionStatusResult)
        assert result.sabr_part is None
        assert processor.stream_protection_status is None
        assert logger.warning.call_count == 1
        logger.warning.assert_called_with(
            'Received an unknown StreamProtectionStatus: StreamProtectionStatus(status=None, max_retries=None)',
        )


class TestNextRequestPolicyPart:
    def test_next_request_policy_part(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        next_request_policy = NextRequestPolicy(target_audio_readahead_ms=123)

        result = processor.process_next_request_policy(next_request_policy)
        assert result is None
        assert processor.next_request_policy is next_request_policy

        # Verify it is overridden in the processor on another call
        next_request_policy = NextRequestPolicy(target_video_readahead_ms=456)
        result = processor.process_next_request_policy(next_request_policy)
        assert result is None
        assert processor.next_request_policy is next_request_policy


class TestFormatInitialization:

    def test_initialize_format(self, logger, base_args):
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id='test_video')
        format_init_metadata_part = FormatInitializationMetadata(
            video_id='test_video',
            format_id=format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        result = processor.process_format_initialization_metadata(format_init_metadata_part)

        assert isinstance(result, ProcessFormatInitializationMetadataResult)
        assert isinstance(result.sabr_part, FormatInitializedSabrPart)
        assert result.sabr_part.format_selector is selector
        assert result.sabr_part.format_id == format_id
        assert len(processor.initialized_formats) == 1
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        expected_initialized_format = InitializedFormat(
            format_id=format_id,
            video_id='test_video',
            mime_type='audio/mp4',
            duration_ms=10000,
            last_segment_number=5,
            end_time_ms=10000,
            format_selector=selector,
            expected_start_sequence_number=1,
        )
        assert initialized_format == expected_initialized_format
        logger.debug.assert_called_with(
            f'Initialized Format: {expected_initialized_format}',
        )

    def test_initialize_format_already_initialized(self, logger, base_args):
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id='test_video')
        format_init_metadata_part = FormatInitializationMetadata(
            video_id='test_video',
            format_id=format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        assert processor.process_format_initialization_metadata(format_init_metadata_part)

        # Now try to initialize it again
        result = processor.process_format_initialization_metadata(
            dataclasses.replace(format_init_metadata_part, total_segments=10))

        assert isinstance(result, ProcessFormatInitializationMetadataResult)
        assert result.sabr_part is None
        logger.trace.assert_called_with(f'Format {format_id} already initialized')
        assert len(processor.initialized_formats) == 1
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.last_segment_number == 5

    def test_initialize_multiple_formats(self, logger, base_args):
        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        caption_selector = make_selector('caption')

        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]
        caption_format_id = caption_selector.format_ids[0]

        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            caption_selection=caption_selector,
            video_id=example_video_id,
        )

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            end_time_ms=10000,
            total_segments=20,
            mime_type='video/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        caption_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=caption_format_id,
            end_time_ms=10000,
            total_segments=10,
            mime_type='text/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        # Process audio format initialization
        audio_result = processor.process_format_initialization_metadata(audio_format_init_metadata)
        assert audio_result.sabr_part.format_selector is audio_selector
        assert audio_result.sabr_part.format_id == audio_format_id
        assert len(processor.initialized_formats) == 1
        assert str(audio_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id)].format_id == audio_format_id

        # Process video format initialization
        video_result = processor.process_format_initialization_metadata(video_format_init_metadata)
        assert video_result.sabr_part.format_selector is video_selector
        assert video_result.sabr_part.format_id == video_format_id
        assert len(processor.initialized_formats) == 2
        assert str(video_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(video_format_id)].format_id == video_format_id

        # Process caption format initialization
        caption_result = processor.process_format_initialization_metadata(caption_format_init_metadata)
        assert caption_result.sabr_part.format_selector is caption_selector
        assert caption_result.sabr_part.format_id == caption_format_id
        assert len(processor.initialized_formats) == 3
        assert str(caption_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(caption_format_id)].format_id == caption_format_id

    def test_initialized_format_not_match_selector(self, logger, base_args):
        selector = make_selector('audio', format_ids=[FormatId(140)])
        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
            audio_selection=selector)

        format_id = FormatId(itag=141)  # Different format id than the selector
        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        with pytest.raises(SabrStreamError, match='does not match any format selector'):
            processor.process_format_initialization_metadata(format_init_metadata_part)

        assert len(processor.initialized_formats) == 0

    def test_initialized_format_match_mimetype(self, logger, base_args):
        selector = make_selector('audio', format_ids=[])
        assert len(selector.format_ids) == 0
        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
            audio_selection=selector,
            video_selection=make_selector('caption'),
        )

        format_id = FormatId(itag=251)
        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        result = processor.process_format_initialization_metadata(format_init_metadata_part)
        assert isinstance(result, ProcessFormatInitializationMetadataResult)
        assert isinstance(result.sabr_part, FormatInitializedSabrPart)
        assert result.sabr_part.format_selector is selector
        assert result.sabr_part.format_id == format_id
        assert len(processor.initialized_formats) == 1

        # If mimetype does not match any selector, it should raise an error
        bad_fmt_init_metadata = dataclasses.replace(
            format_init_metadata_part, mime_type='video/mp4', format_id=FormatId(itag=248))
        with pytest.raises(SabrStreamError, match='does not match any format selector'):
            processor.process_format_initialization_metadata(bad_fmt_init_metadata)

        assert len(processor.initialized_formats) == 1

    def test_discard_media(self, logger, base_args):
        # Discard and only match by format id
        audio_selector = make_selector('audio', discard_media=True)
        audio_format_id = audio_selector.format_ids[0]

        # Discard any video
        video_selector = make_selector('video', format_ids=[], discard_media=True)
        assert len(video_selector.format_ids) == 0
        video_format_id = FormatId(itag=248)

        # xxx: Caption selector not specified, should be discarded by default
        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
            audio_selection=audio_selector,
            video_selection=video_selector,
        )

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        # Process audio format initialization
        audio_result = processor.process_format_initialization_metadata(audio_format_init_metadata)
        # When discarding, should not return a sabr_part
        assert isinstance(audio_result, ProcessFormatInitializationMetadataResult)
        assert audio_result.sabr_part is None
        assert len(processor.initialized_formats) == 1
        assert str(audio_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id)].format_id == audio_format_id
        assert processor.initialized_formats[str(audio_format_id)].discard is True

        # The format should be marked as completely buffered
        assert len(processor.initialized_formats[str(audio_format_id)].consumed_ranges) == 1
        consumed_range = processor.initialized_formats[str(audio_format_id)].consumed_ranges[0]
        assert consumed_range.start_sequence_number == 0
        assert consumed_range.end_sequence_number >= 5
        assert consumed_range.start_time_ms == 0
        assert consumed_range.duration_ms >= 10000

        # Process video format initialization. This should match the selector but be discarded.
        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            end_time_ms=10000,
            total_segments=20,
            mime_type='video/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        video_result = processor.process_format_initialization_metadata(video_format_init_metadata)
        assert video_result.sabr_part is None
        assert len(processor.initialized_formats) == 2
        assert str(video_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(video_format_id)].format_id == video_format_id
        assert processor.initialized_formats[str(video_format_id)].discard is True

        # The format should be marked as completely buffered
        assert len(processor.initialized_formats[str(video_format_id)].consumed_ranges) == 1
        consumed_range = processor.initialized_formats[str(video_format_id)].consumed_ranges[0]
        assert consumed_range.start_sequence_number == 0
        assert consumed_range.end_sequence_number >= 20
        assert consumed_range.start_time_ms == 0
        assert consumed_range.duration_ms >= 10000

        # Process a caption format initialization. This should be discarded by default as no selector was specified.
        caption_format_id = FormatId(itag=386)
        # Simulate no duration data (for livestreams with no live_metadata)
        caption_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=caption_format_id,
            mime_type='text/mp4',
        )

        caption_result = processor.process_format_initialization_metadata(caption_format_init_metadata)
        assert caption_result.sabr_part is None
        assert len(processor.initialized_formats) == 3
        assert str(caption_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(caption_format_id)].format_id == caption_format_id
        assert processor.initialized_formats[str(caption_format_id)].discard is True

        # The format should be marked as completely buffered
        assert len(processor.initialized_formats[str(caption_format_id)].consumed_ranges) == 1
        consumed_range = processor.initialized_formats[str(caption_format_id)].consumed_ranges[0]
        assert consumed_range.start_sequence_number == 0
        assert consumed_range.end_sequence_number >= 99999999
        assert consumed_range.start_time_ms == 0
        assert consumed_range.duration_ms >= 99999999

    def test_no_duration(self, logger, base_args):
        # Test the case where no duration is provided
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id=example_video_id)

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=None,  # No end time
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=None,
            duration_timescale=None,
        )

        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats

    def test_video_id_mismatch(self, logger, base_args):
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id='video_1')

        format_init_metadata_part = FormatInitializationMetadata(
            video_id='video_2',
            format_id=format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        with pytest.raises(SabrStreamError, match='Received unexpected Format Initialization Metadata for video video_2'):
            processor.process_format_initialization_metadata(format_init_metadata_part)

        assert len(processor.initialized_formats) == 0

    def test_selector_in_use(self, logger, base_args):
        # Test that if a format selector is already in use, it raises an error
        selector = make_selector('audio', format_ids=[])
        audio_format_id = FormatId(itag=140)
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id=example_video_id)

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(audio_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id)].format_selector is selector

        with pytest.raises(SabrStreamError, match='Changing formats is not currently supported'):
            processor.process_format_initialization_metadata(
                dataclasses.replace(format_init_metadata_part, format_id=FormatId(itag=141)))

    def test_discarded_selector_in_use(self, logger, base_args):
        # Test that if a discarded format selector is already in use, it allows another format to use it
        selector = make_selector('audio', format_ids=[], discard_media=True)
        audio_format_id_1 = FormatId(itag=140)
        audio_format_id_2 = FormatId(itag=141)
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id=example_video_id)
        format_init_metadata_part_1 = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id_1,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part_1)
        assert str(audio_format_id_1) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id_1)].format_selector is selector
        assert processor.initialized_formats[str(audio_format_id_1)].discard is True
        format_init_metadata_part_2 = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id_2,
            end_time_ms=10000,
            total_segments=5,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part_2)
        assert str(audio_format_id_2) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id_2)].format_selector is selector
        assert processor.initialized_formats[str(audio_format_id_2)].discard is True
        assert str(audio_format_id_1) not in processor.initialized_formats

        logger.debug.assert_any_call(
            f'Format selector audio is already in use by discarded format {audio_format_id_1}, '
            f'allowing format change to {audio_format_id_2}')

    def test_no_segment_count(self, logger, base_args):
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id=example_video_id)

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=10000,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(format_id)].last_segment_number is None

    def test_total_segment_count_live_metadata(self, logger, base_args):
        # Test that total_segments is set from live_metadata when not in the format
        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]
        processor = SabrProcessor(
            **base_args, audio_selection=audio_selector, video_selection=video_selector,
            video_id=example_video_id)

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            end_time_ms=10000,
            mime_type='audio/mp4',
            duration_ticks=10000,
            duration_timescale=1000)

        processor.broadcast_state = BroadcastState(head_sequence_number=10)
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(audio_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(audio_format_id)].last_segment_number == 10

        # Live metadata should not override total_segments if it is present
        video_format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            end_time_ms=10000,
            # This should take precedence over live_metadata.
            # Generally, this should only ever be greater than the live_metadata value.
            # Never seen this be present for livestreams at this time.
            total_segments=9,
            mime_type='video/mp4',
            duration_ticks=10000,
            duration_timescale=1000,
        )

        processor.process_format_initialization_metadata(video_format_init_metadata_part)
        assert str(video_format_id) in processor.initialized_formats
        assert processor.initialized_formats[str(video_format_id)].last_segment_number == 9

    def test_set_expected_start_segment_vod(self, logger, base_args):
        # Should set the expected_start_sequence_number to 1 when:
        # 1. start_time_ms and player_time_ms are 0
        # 2. Not live or post_live
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=example_video_id,
            start_time_ms=0,
        )

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=60000,
            total_segments=12,
            mime_type='audio/mp4',
            duration_ticks=60000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.expected_start_sequence_number == 1

    def test_set_expected_start_segment_vod_different_player_time(self, logger, base_args):
        # Should set the expected_start_sequence_number to 1 when:
        # 1. start_time_ms is 0
        # 2. player_time_ms is > 0
        # 3. is a vod
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=example_video_id,
            start_time_ms=0,
        )
        processor.client_abr_state.player_time_ms = 5000

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=60000,
            total_segments=12,
            mime_type='audio/mp4',
            duration_ticks=60000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.expected_start_sequence_number == 1

    def test_not_set_expected_start_segment_live(self, logger, base_args):
        # Should NOT set the expected_start_sequence_number when broadcast is live
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=example_video_id,
            start_time_ms=0,
        )
        processor.is_broadcast = True

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=60000,
            total_segments=12,
            mime_type='audio/mp4',
            duration_ticks=60000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.expected_start_sequence_number is None

    def test_not_set_expected_start_segment_post_live(self, logger, base_args):
        # Should NOT set the expected_start_sequence_number when stream is post_live
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=example_video_id,
            start_time_ms=0,
            post_live=True,
        )

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=60000,
            total_segments=12,
            mime_type='audio/mp4',
            duration_ticks=60000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.expected_start_sequence_number is None

    def test_not_set_expected_start_segment_nonzero_start_time(self, logger, base_args):
        # Should NOT set the expected_start_sequence_number when start_time_ms is non-zero
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=example_video_id,
            start_time_ms=5000,
        )

        format_init_metadata_part = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=format_id,
            end_time_ms=60000,
            total_segments=12,
            mime_type='audio/mp4',
            duration_ticks=60000,
            duration_timescale=1000,
        )
        processor.process_format_initialization_metadata(format_init_metadata_part)
        assert str(format_id) in processor.initialized_formats
        initialized_format = processor.initialized_formats[str(format_id)]
        assert initialized_format.expected_start_sequence_number is None


class TestFormatResume:
    def test_resume_both(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        consumed_ranges = [
            ConsumedRange(
                start_sequence_number=1, end_sequence_number=1,
                start_time_ms=0, duration_ms=1000),
        ]

        processor.resume_format(fim.format_id, has_init_segment=True, consumed_ranges=consumed_ranges)

        initialized_format = processor.initialized_formats[str(fim.format_id)]
        assert initialized_format.init_segment is True
        assert initialized_format.consumed_ranges == consumed_ranges

    def test_resume_nothing(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        processor.resume_format(fim.format_id)

        initialized_format = processor.initialized_formats[str(fim.format_id)]
        assert initialized_format.init_segment is None
        assert initialized_format.consumed_ranges == []

    def test_resume_only_init_segment(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        processor.resume_format(fim.format_id, has_init_segment=True)

        initialized_format = processor.initialized_formats[str(fim.format_id)]
        assert initialized_format.init_segment is True
        assert initialized_format.consumed_ranges == []

    def test_resume_only_consumed_ranges(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        consumed_ranges = [
            ConsumedRange(
                start_sequence_number=1, end_sequence_number=1,
                start_time_ms=0, duration_ms=1000),
        ]

        processor.resume_format(fim.format_id, consumed_ranges=consumed_ranges)

        initialized_format = processor.initialized_formats[str(fim.format_id)]
        assert initialized_format.init_segment is None
        assert initialized_format.consumed_ranges == consumed_ranges

    def test_resume_fails_after_init_segment_received(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        initialized_format = processor.initialized_formats[str(fim.format_id)]
        initialized_format.init_segment = True

        consumed_ranges = [
            ConsumedRange(
                start_sequence_number=1, end_sequence_number=1,
                start_time_ms=0, duration_ms=1000),
        ]
        with pytest.raises(ValueError) as exc_info:
            processor.resume_format(fim.format_id, consumed_ranges=consumed_ranges)
        assert str(exc_info.value) == f'Unable to resume format {fim.format_id}: must be resumed before receiving data'

    def test_resume_fails_after_data_received(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        initialized_format = processor.initialized_formats[str(fim.format_id)]
        initialized_format.consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1, end_sequence_number=1,
                start_time_ms=0, duration_ms=1000),
        ])

        with pytest.raises(ValueError) as exc_info:
            processor.resume_format(fim.format_id, has_init_segment=True)
        assert str(exc_info.value) == f'Unable to resume format {fim.format_id}: must be resumed before receiving data'

    def test_resume_requires_initialized_format(self, logger, base_args):
        selector = make_selector('audio')
        format_id = selector.format_ids[0]
        processor = SabrProcessor(**base_args, audio_selection=selector, video_id=example_video_id)

        with pytest.raises(ValueError) as exc_info:
            processor.resume_format(format_id, has_init_segment=True)
        assert str(exc_info.value) == f'Unable to resume format {format_id}: format not yet initialized'

    def test_resume_fails_partial_segment_present(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        processor.process_media_header(make_media_header(selector, sequence_no=1))

        with pytest.raises(
            ValueError,
        ) as exc_info:
            processor.resume_format(fim.format_id, has_init_segment=True)

        assert str(exc_info.value) == f'Unable to resume format {fim.format_id}: must be resumed before receiving data'

    def test_multiple_resume_fails(self, logger, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(**base_args, audio_selection=selector)
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        processor.resume_format(fim.format_id, has_init_segment=True)

        with pytest.raises(ValueError) as exc_info:
            processor.resume_format(fim.format_id, has_init_segment=True)
        assert str(exc_info.value) == f'Unable to resume format {fim.format_id}: must be resumed before receiving data'


class TestLiveMetadata:

    def test_live_metadata_initialization(self, base_args):
        processor = SabrProcessor(**base_args)
        assert processor.broadcast_state is None

    def test_live_metadata_update(self, base_args):
        processor = SabrProcessor(**base_args)
        live_metadata = LiveMetadata(head_sequence_number=10)

        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert len(result.seek_sabr_parts) == 0
        # No min/max available to calculate
        assert result.broadcast_state_part is None
        first_live_state = processor.broadcast_state
        assert isinstance(processor.broadcast_state, BroadcastState)
        assert processor.broadcast_state.head_sequence_number == live_metadata.head_sequence_number

        # Ensure new live_metadata replaces the old one
        live_metadata = dataclasses.replace(live_metadata, head_sequence_number=20)
        result = processor.process_live_metadata(live_metadata)

        assert isinstance(result, ProcessLiveMetadataResult)
        assert len(result.seek_sabr_parts) == 0
        assert isinstance(processor.broadcast_state, BroadcastState)
        assert processor.broadcast_state is not first_live_state
        assert processor.broadcast_state.head_sequence_number == live_metadata.head_sequence_number
        # No min/max available to calculate
        assert result.broadcast_state_part is None

    def test_live_metadata_no_head_sequence_time_ms(self, base_args):
        processor = SabrProcessor(**base_args)
        live_metadata = LiveMetadata(head_sequence_number=10, head_sequence_time_ms=None)

        processor.process_live_metadata(live_metadata)
        assert isinstance(processor.broadcast_state, BroadcastState)
        assert processor.broadcast_state.head_sequence_number == live_metadata.head_sequence_number
        assert processor.broadcast_state.head_sequence_time_ms == live_metadata.head_sequence_time_ms

    def test_live_metadata_with_head_sequence_time_ms(self, base_args):
        processor = SabrProcessor(**base_args)
        live_metadata = LiveMetadata(head_sequence_number=10, head_sequence_time_ms=5000)

        processor.process_live_metadata(live_metadata)
        assert isinstance(processor.broadcast_state, BroadcastState)
        assert processor.broadcast_state.head_sequence_number == live_metadata.head_sequence_number
        assert processor.broadcast_state.head_sequence_time_ms == live_metadata.head_sequence_time_ms

    def test_live_metadata_with_min_max_seekable(self, base_args):
        processor = SabrProcessor(**base_args)
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=5000,
            min_seekable_time_ticks=1000,
            min_seekable_timescale=100,
            max_seekable_time_ticks=10000000,
            max_seekable_timescale=10000,
        )

        processor.process_live_metadata(live_metadata)
        assert isinstance(processor.broadcast_state, BroadcastState)
        assert processor.broadcast_state.head_sequence_number == live_metadata.head_sequence_number
        assert processor.broadcast_state.head_sequence_time_ms == live_metadata.head_sequence_time_ms
        assert processor.broadcast_state.min_seekable_time_ms == 10000
        assert processor.broadcast_state.max_seekable_time_ms == 1000000

    def test_update_izf_total_segments(self, base_args):

        live_metadata = LiveMetadata(head_sequence_number=10)
        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id)

        # Initialize both audio and video formats
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )

        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)
        assert len(processor.initialized_formats) == 2

        # Process live metadata
        processor.process_live_metadata(live_metadata)
        assert processor.broadcast_state

        # Check that total_segments is updated in both formats
        assert processor.initialized_formats[str(audio_format_id)].last_segment_number == 10
        assert processor.initialized_formats[str(video_format_id)].last_segment_number == 10

    def test_min_seekable_time_ms_less_than_player_time_ms(self, base_args):
        # If min_seekable_time_ms is greater or equal to player time, there should not be a seek
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=50000,
            min_seekable_timescale=10000)

        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id,
            start_time_ms=5001)

        assert processor.client_abr_state.player_time_ms == 5001

        # Initialize both audio and video formats
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )

        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)
        assert len(processor.initialized_formats) == 2

        # Process live metadata
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert len(result.seek_sabr_parts) == 0
        assert processor.broadcast_state
        assert processor.client_abr_state.player_time_ms == 5001

        for izf in processor.initialized_formats.values():
            assert izf.seek_ms is None

    def test_min_seekable_time_ms_greater_than_player_time_ms(self, base_args, logger):
        # If min_seekable_time_ms is less than player time, there should be a seek
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=50000,
            min_seekable_timescale=10000,
        )

        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id,
            start_time_ms=4999)

        assert processor.client_abr_state.player_time_ms == 4999

        # Initialize both audio and video formats
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )

        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)
        assert len(processor.initialized_formats) == 2

        # Add a dummy previous segment to each format - this should be cleared on seek
        for izf in processor.initialized_formats.values():
            izf.previous_segment = Segment(
                format_id=izf.format_id,
            )

        # Process live metadata
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert len(result.seek_sabr_parts) == 2
        assert processor.broadcast_state
        assert processor.client_abr_state.player_time_ms == 5000

        for seek_part in result.seek_sabr_parts:
            assert isinstance(seek_part, MediaSeekSabrPart)
            assert seek_part.format_id in (audio_format_id, video_format_id)
            assert seek_part.format_selector in (audio_selector, video_selector)

        # Initialized formats should be marked as seeking
        for izf in processor.initialized_formats.values():
            assert izf.seek_ms == 5000
            # Should retain previous segment on seeking
            assert izf.previous_segment

        logger.debug.assert_called_with('Player time 4999 is less than min seekable time 5000, simulating server seek')

    def test_clear_ssap_playback_infos_on_seek(self, logger, base_args):
        # If min_seekable_time_ms is less than player time, there should be a seek and SSAP playback infos cleared
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=50000,
            min_seekable_timescale=10000,
        )

        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id,
            start_time_ms=4999)

        assert processor.client_abr_state.player_time_ms == 4999

        # Initialize both audio and video formats
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )

        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)
        assert len(processor.initialized_formats) == 2

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(identifier='new_identifier')]))

        assert len(processor.ssap_playback_infos) == 1

        # Process live metadata
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert len(result.seek_sabr_parts) == 2
        assert processor.broadcast_state
        assert processor.client_abr_state.player_time_ms == 5000

        # Ad cue points should be cleared on seek
        assert len(processor.ssap_playback_infos) == 0
        logger.debug.assert_called_with('Player time 4999 is less than min seekable time 5000, simulating server seek')
        logger.trace.assert_called_with('Clearing all SSAP playback infos due to simulated server seek')

    def test_live_sabr_part_full_stream_available(self, logger, base_args):
        # If live metadata is received and the entire stream is available, should return a LiveSabrPart with full stream available
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=0,
            min_seekable_timescale=1,
            max_seekable_time_ticks=10000000,
            max_seekable_timescale=500,
        )

        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
        )

        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert result.broadcast_state_part is not None
        assert result.broadcast_state_part.full_stream_available is True
        assert result.broadcast_state_part.available_dvr_window_ms == 20000000
        logger.trace.assert_any_call('Available DVR window: 20000000ms')

    def test_live_sabr_part_full_stream_unavailable(self, logger, base_args):
        # If min_seekable_time_ms is greater than 0, should return a LiveSabrPart with full stream unavailable
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=50000,
            min_seekable_timescale=10000,
            max_seekable_time_ticks=10000000,
            max_seekable_timescale=10000,
        )

        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
        )
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert result.broadcast_state_part is not None
        assert result.broadcast_state_part.full_stream_available is False
        assert result.broadcast_state_part.available_dvr_window_ms == 995000
        logger.trace.assert_any_call('Available DVR window: 995000ms')

    def test_live_sabr_part_min_seekable_time_ms_none(self, logger, base_args):
        # If min_seekable_time_ms is None, cannot calculate LiveSabrPart
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=None,
            min_seekable_timescale=None,
            max_seekable_time_ticks=10000000,
            max_seekable_timescale=10000,
        )

        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
        )
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert result.broadcast_state_part is None

    def test_live_sabr_part_max_seekable_time_ms_none(self, logger, base_args):
        # If max_seekable_time_ms is None, cannot calculate LiveSabrPart
        live_metadata = LiveMetadata(
            head_sequence_number=10,
            head_sequence_time_ms=10000,
            min_seekable_time_ticks=50000,
            min_seekable_timescale=10000,
            max_seekable_time_ticks=None,
            max_seekable_timescale=None,
        )

        processor = SabrProcessor(
            **base_args,
            video_id=example_video_id,
        )
        result = processor.process_live_metadata(live_metadata)
        assert isinstance(result, ProcessLiveMetadataResult)
        assert result.broadcast_state_part is None


class TestSabrContextUpdate:
    def test_initialization(self, base_args):
        processor = SabrProcessor(**base_args)
        assert len(processor.sabr_context_updates) == 0
        assert len(processor.sabr_contexts_to_send) == 0

    def test_invalid_sabr_context_update(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        invalid_update = SabrContextUpdate()
        processor.process_sabr_context_update(invalid_update)

        assert len(processor.sabr_context_updates) == 0
        assert len(processor.sabr_contexts_to_send) == 0
        logger.warning.assert_called_with('Received an invalid SabrContextUpdate, ignoring')

    def test_valid_sabr_context_update(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        valid_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        )
        processor.process_sabr_context_update(valid_update)

        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[valid_update.type] == valid_update
        assert len(processor.sabr_contexts_to_send) == 1
        assert valid_update.type in processor.sabr_contexts_to_send
        logger.debug.assert_called_with(f'Registered SabrContextUpdate {valid_update}')

    def test_not_send_by_default(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        valid_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "value"}',
            send_by_default=False,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        )
        processor.process_sabr_context_update(valid_update)
        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[valid_update.type] == valid_update
        assert len(processor.sabr_contexts_to_send) == 0

    def test_write_policy_overwrite(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        first_ctx_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        )
        processor.process_sabr_context_update(first_ctx_update)

        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[first_ctx_update.type] == first_ctx_update
        assert len(processor.sabr_contexts_to_send) == 1
        assert first_ctx_update.type in processor.sabr_contexts_to_send

        second_ctx_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "new_value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        )

        processor.process_sabr_context_update(second_ctx_update)
        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[second_ctx_update.type] == second_ctx_update
        assert len(processor.sabr_contexts_to_send) == 1
        assert second_ctx_update.type in processor.sabr_contexts_to_send

    def test_write_policy_keep_existing(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        first_ctx_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.KEEP_EXISTING,
        )
        processor.process_sabr_context_update(first_ctx_update)

        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[first_ctx_update.type] == first_ctx_update
        assert len(processor.sabr_contexts_to_send) == 1
        assert first_ctx_update.type in processor.sabr_contexts_to_send

        second_ctx_update = SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "new_value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.KEEP_EXISTING,
        )

        processor.process_sabr_context_update(second_ctx_update)
        assert len(processor.sabr_context_updates) == 1
        assert processor.sabr_context_updates[first_ctx_update.type] == first_ctx_update
        assert len(processor.sabr_contexts_to_send) == 1
        assert first_ctx_update.type in processor.sabr_contexts_to_send
        logger.debug.assert_called_with(
            'Received a SABR Context Update with write_policy=KEEP_EXISTING '
            'matching an existing SABR Context Update. Ignoring update')

    def test_set_sabr_context_update_sending_policy(self, base_args, logger):
        processor = SabrProcessor(**base_args)

        processor.process_sabr_context_update(SabrContextUpdate(
            type=3,
            scope=SabrContextUpdate.SabrContextScope.PLAYBACK,
            value=b'{"key": "value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        ))

        processor.process_sabr_context_update(SabrContextUpdate(
            type=4,
            scope=SabrContextUpdate.SabrContextScope.REQUEST,
            value=b'{"key": "value"}',
            send_by_default=True,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.KEEP_EXISTING,
        ))

        processor.process_sabr_context_update(SabrContextUpdate(
            type=5,
            scope=SabrContextUpdate.SabrContextScope.CONTENT_ADS,
            value=b'{"key": "value"}',
            send_by_default=False,
            write_policy=SabrContextUpdate.SabrContextWritePolicy.OVERWRITE,
        ))

        assert len(processor.sabr_context_updates) == 3
        assert len(processor.sabr_contexts_to_send) == 2
        assert 3 in processor.sabr_contexts_to_send
        assert 4 in processor.sabr_contexts_to_send
        assert 5 not in processor.sabr_contexts_to_send

        # Sending policy should update what contexts are sent
        processor.process_sabr_context_sending_policy(
            SabrContextSendingPolicy(
                start_policy=[5, 6],
                stop_policy=[3, 0],
                discard_policy=[4, 7]))

        assert len(processor.sabr_context_updates) == 2
        assert len(processor.sabr_contexts_to_send) == 3
        assert 5 in processor.sabr_contexts_to_send
        assert 4 in processor.sabr_contexts_to_send  # discarding does not remove from contexts to send
        assert 6 in processor.sabr_contexts_to_send
        assert all(n not in processor.sabr_contexts_to_send for n in [3, 0, 7])
        assert 4 not in processor.sabr_context_updates


class TestCuepointList:
    def test_initialization(self, base_args):
        processor = SabrProcessor(**base_args)
        assert processor.ssap_playback_infos == {}

    def test_ignores_missing_cuepoint(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        cuepoint_info = CuepointInfo(track_type=TrackType.AUDIO)

        processor.process_cuepoint_list(CuepointList(ssap_infos=[cuepoint_info]))

        assert processor.ssap_playback_infos == {}
        logger.warning.assert_called_with(f'Received CuepointInfo without cuepoint, ignoring: {cuepoint_info}')

    def test_ignores_missing_identifier(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        cuepoint = Cuepoint(type=CuepointType.AD, event=CuepointEvent.START)

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(cuepoint=cuepoint)]))

        assert processor.ssap_playback_infos == {}
        logger.warning.assert_called_with(f'Received Cuepoint without identifier, ignoring: {cuepoint}')

    def test_stop_unknown_identifier_ignored(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        cuepoint = Cuepoint(
            type=CuepointType.AD,
            event=CuepointEvent.STOP,
            identifier='unknown_identifier',
        )

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(cuepoint=cuepoint)]))

        assert processor.ssap_playback_infos == {}
        logger.trace.assert_called_with(
            f'Received SSAP cuepoint STOP event for unknown cuepoint identifier, ignoring: {cuepoint}')

    def test_stop_known_identifier_clears_entry(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(identifier='known_identifier')]))
        logger.reset_mock()

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(
            identifier='known_identifier',
            event=CuepointEvent.STOP,
        )]))

        assert processor.ssap_playback_infos == {}
        logger.trace.assert_called_with('Cleared SSAP playback info for cuepoint known_identifier due to STOP event')

    def test_registers_new_identifier(self, logger, base_args):
        processor = SabrProcessor(**base_args)

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(identifier='new_identifier')]))

        assert set(processor.ssap_playback_infos) == {'new_identifier'}
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.cuepoint_id == 'new_identifier'
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        assert processor.ssap_playback_infos['new_identifier'].end_time_ms is None
        logger.trace.assert_called_with(
            f"Registered SSAP playback info for cuepoint new_identifier due to START event: {processor.ssap_playback_infos['new_identifier']}")

    def test_non_stop_existing_identifier_ignored(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        cuepoint = Cuepoint(
            type=CuepointType.AD,
            event=CuepointEvent.CONTINUE,
            identifier='existing_identifier',
        )
        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(identifier='existing_identifier')]))
        logger.reset_mock()

        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(cuepoint=cuepoint)]))

        assert set(processor.ssap_playback_infos) == {'existing_identifier'}
        assert processor.ssap_playback_infos['existing_identifier'].ssap_playback_info.cuepoint_id == 'existing_identifier'
        assert processor.ssap_playback_infos['existing_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        logger.trace.assert_called_with(
            f'Received SSAP cuepoint CONTINUE event for existing cuepoint identifier, ignoring: {cuepoint}')

    def test_processes_multiple_cuepoints_in_one_list(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        missing_cuepoint_info = CuepointInfo(track_type=TrackType.AUDIO)
        missing_identifier = Cuepoint(type=CuepointType.AD, event=CuepointEvent.START)
        unknown_stop = Cuepoint(
            type=CuepointType.AD,
            event=CuepointEvent.STOP,
            identifier='unknown_identifier',
        )
        existing_continue = Cuepoint(
            type=CuepointType.AD,
            event=CuepointEvent.CONTINUE,
            identifier='new_identifier',
        )

        processor.process_cuepoint_list(CuepointList(ssap_infos=[
            make_cuepoint_info(identifier='new_identifier'),
            make_cuepoint_info(cuepoint=existing_continue),
            make_cuepoint_info(identifier='stopped_identifier'),
            make_cuepoint_info(
                identifier='stopped_identifier',
                event=CuepointEvent.STOP,
                track_type=TrackType.VIDEO,
            ),
            make_cuepoint_info(cuepoint=unknown_stop),
            CuepointInfo(cuepoint=missing_identifier, track_type=TrackType.AUDIO),
            missing_cuepoint_info,
        ]))

        assert set(processor.ssap_playback_infos) == {'new_identifier'}
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.cuepoint_id == 'new_identifier'
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        logger.trace.assert_any_call(
            f"Registered SSAP playback info for cuepoint new_identifier due to START event: {processor.ssap_playback_infos['new_identifier']}")
        logger.trace.assert_any_call(
            f'Received SSAP cuepoint CONTINUE event for existing cuepoint identifier, ignoring: {existing_continue}')
        assert any(
            call.args[0].startswith('Registered SSAP playback info for cuepoint stopped_identifier due to START event:')
            for call in logger.trace.call_args_list)
        logger.trace.assert_any_call('Cleared SSAP playback info for cuepoint stopped_identifier due to STOP event')
        logger.trace.assert_any_call(
            f'Received SSAP cuepoint STOP event for unknown cuepoint identifier, ignoring: {unknown_stop}')
        logger.warning.assert_any_call(f'Received Cuepoint without identifier, ignoring: {missing_identifier}')
        logger.warning.assert_any_call(f'Received CuepointInfo without cuepoint, ignoring: {missing_cuepoint_info}')

    def test_enables_multiple_identifiers(self, base_args):
        processor = SabrProcessor(**base_args)

        processor.process_cuepoint_list(CuepointList(ssap_infos=[
            make_cuepoint_info(identifier='first_identifier', event=CuepointEvent.PREDICT_START),
            make_cuepoint_info(
                identifier='second_identifier',
                event=CuepointEvent.INSERTION,
                track_type=TrackType.VIDEO,
            ),
        ]))
        assert len(processor.ssap_playback_infos) == 2
        assert set(processor.ssap_playback_infos) == {'first_identifier', 'second_identifier'}
        request_vpabr = build_vpabr_request(processor)
        assert {cuepoint.cuepoint_id for cuepoint in request_vpabr.ssap_playback_infos} == {'first_identifier', 'second_identifier'}
        assert {cuepoint.state for cuepoint in request_vpabr.ssap_playback_infos} == {AdState.RATECONTROL_CLIENT}

    def test_register_identifier_no_duration_secs(self, logger, base_args):
        # should register an identifier without duration information but with start time
        processor = SabrProcessor(**base_args)

        cuepoint = make_cuepoint_info(identifier='new_identifier', start_time_ms=1000)
        assert cuepoint.cuepoint.total_duration_sec is None

        processor.process_cuepoint_list(CuepointList(ssap_infos=[cuepoint]))

        assert set(processor.ssap_playback_infos) == {'new_identifier'}
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.cuepoint_id == 'new_identifier'
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        assert processor.ssap_playback_infos['new_identifier'].end_time_ms is None
        logger.trace.assert_called_with(
            f"Registered SSAP playback info for cuepoint new_identifier due to START event: {processor.ssap_playback_infos['new_identifier']}")

    def test_register_identifier_no_start_time(self, logger, base_args):
        # should register an identifier without start time information but with duration secs
        processor = SabrProcessor(**base_args)

        cuepoint = make_cuepoint_info(identifier='new_identifier', duration_ms=1000)
        assert cuepoint.time_range is None

        processor.process_cuepoint_list(CuepointList(ssap_infos=[cuepoint]))

        assert set(processor.ssap_playback_infos) == {'new_identifier'}
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.cuepoint_id == 'new_identifier'
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        assert processor.ssap_playback_infos['new_identifier'].end_time_ms is None
        logger.trace.assert_called_with(
            f"Registered SSAP playback info for cuepoint new_identifier due to START event: {processor.ssap_playback_infos['new_identifier']}")

    def test_register_identifier_with_time(self, logger, base_args):
        # should register an identifier with duration information
        processor = SabrProcessor(**base_args)

        cuepoint = make_cuepoint_info(identifier='new_identifier', duration_ms=1000, start_time_ms=1)

        processor.process_cuepoint_list(CuepointList(ssap_infos=[cuepoint]))

        assert set(processor.ssap_playback_infos) == {'new_identifier'}
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.cuepoint_id == 'new_identifier'
        assert processor.ssap_playback_infos['new_identifier'].ssap_playback_info.state == AdState.RATECONTROL_CLIENT
        assert processor.ssap_playback_infos['new_identifier'].end_time_ms == 1001
        logger.trace.assert_called_with(
            f"Registered SSAP playback info for cuepoint new_identifier due to START event: {processor.ssap_playback_infos['new_identifier']}")

    def test_ssap_playback_info_uses_cuepoint_playhead_offset(self, base_args):
        processor = SabrProcessor(**base_args)
        cuepoint_info = make_cuepoint_info(
            identifier='offset_identifier', duration_ms=2000, start_time_ms=5000)
        cuepoint_info.cuepoint.playhead_time_sec = 1.25

        processor.process_cuepoint_list(CuepointList(ssap_infos=[cuepoint_info]))

        ssap_info = build_vpabr_request(processor).ssap_playback_infos[0]
        assert ssap_info.cuepoint_id == 'offset_identifier'
        assert ssap_info.state == AdState.RATECONTROL_CLIENT
        assert ssap_info.start_time_ms == 3750
        assert ssap_info.duration_ms == 2000
        assert processor.ssap_playback_infos['offset_identifier'].end_time_ms == 5750

    def test_clear_expired_ssap_playback_infos(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        processor.process_cuepoint_list(CuepointList(ssap_infos=[
            # should be cleared when player time exceeds 31000ms
            make_cuepoint_info(identifier='old_identifier', duration_ms=1000, start_time_ms=0),
            # should be cleared when player time exceeds 33000ms
            make_cuepoint_info(identifier='new_identifier', duration_ms=1000, start_time_ms=2000),
            # should not be cleared automatically as no duration info
            make_cuepoint_info(identifier='no_time_identifier'),
        ]))
        assert set(processor.ssap_playback_infos) == {'old_identifier', 'new_identifier', 'no_time_identifier'}

        processor.clear_expired_ssap_playback_infos()
        assert set(processor.ssap_playback_infos) == {'old_identifier', 'new_identifier', 'no_time_identifier'}

        processor.player_time_ms = 1000
        processor.clear_expired_ssap_playback_infos()
        assert set(processor.ssap_playback_infos) == {'old_identifier', 'new_identifier', 'no_time_identifier'}

        processor.player_time_ms = 31000
        processor.clear_expired_ssap_playback_infos()
        assert set(processor.ssap_playback_infos) == {'old_identifier', 'new_identifier', 'no_time_identifier'}

        processor.player_time_ms = 31001
        processor.clear_expired_ssap_playback_infos()
        logger.trace.assert_called_with(
            'Removed SSAP playback info for cuepoint old_identifier because its end time (1000ms) plus '
            '30000ms retention period (expiry 31000ms) is less than player time 31001ms')
        assert set(processor.ssap_playback_infos) == {'new_identifier', 'no_time_identifier'}

        processor.player_time_ms = 33001
        processor.clear_expired_ssap_playback_infos()
        assert set(processor.ssap_playback_infos) == {'no_time_identifier'}
        logger.trace.assert_called_with(
            'Removed SSAP playback info for cuepoint new_identifier because its end time (3000ms) plus '
            '30000ms retention period (expiry 33000ms) is less than player time 33001ms')


class TestSabrSeek:
    def test_invalid_sabr_seek(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        processor.is_broadcast = True
        invalid_seek = SabrSeek(seek_time_ticks=100, timescale=None)
        with pytest.raises(SabrStreamError, match='Server sent a SabrSeek part that is missing required seek data'):
            processor.process_sabr_seek(invalid_seek)
        assert processor.client_abr_state.player_time_ms == 0

    def test_sabr_seek(self, logger, base_args):
        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id)
        processor.is_broadcast = True
        assert processor.client_abr_state.player_time_ms == 0

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )
        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)
        assert len(processor.initialized_formats) == 2

        # Add a dummy previous segment to each format - this should NOT be cleared on seek
        for izf in processor.initialized_formats.values():
            izf.previous_segment = Segment(
                format_id=izf.format_id,
            )

        sabr_seek = SabrSeek(
            seek_time_ticks=56000,
            timescale=10000,
        )

        result = processor.process_sabr_seek(sabr_seek)
        assert isinstance(result, ProcessSabrSeekResult)
        assert len(result.seek_sabr_parts) == 2
        assert processor.client_abr_state.player_time_ms == 5600
        for seek_part in result.seek_sabr_parts:
            assert isinstance(seek_part, MediaSeekSabrPart)
            assert seek_part.format_id in (audio_format_id, video_format_id)
            assert seek_part.format_selector in (audio_selector, video_selector)

        for izf in processor.initialized_formats.values():
            assert izf.seek_ms == 5600
            # Should retain previous segment on seeking
            assert izf.previous_segment

        logger.debug.assert_called_with('Seeking to 5600ms')

    def test_sabr_seek_clears_ssap_playback_infos(self, logger, base_args):
        processor = SabrProcessor(**base_args)
        processor.is_broadcast = True
        processor.process_cuepoint_list(CuepointList(ssap_infos=[make_cuepoint_info(identifier='test_identifier')]))
        assert set(processor.ssap_playback_infos) == {'test_identifier'}

        sabr_seek = SabrSeek(
            seek_time_ticks=56000,
            timescale=10000,
        )

        processor.process_sabr_seek(sabr_seek)

        assert processor.ssap_playback_infos == {}
        logger.debug.assert_called_with('Seeking to 5600ms')
        logger.trace.assert_called_with('Clearing all SSAP playback infos due to seek')

    def test_sabr_seek_vod_fails(self, logger, base_args):
        # Should fail if get a SabrSeek for a VOD stream.
        # We only expect to receive SabrSeek for live streams,
        # and receiving one for VOD is unexpected and can cause corrupted download.
        audio_selector = make_selector('audio')
        video_selector = make_selector('video')
        audio_format_id = audio_selector.format_ids[0]
        video_format_id = video_selector.format_ids[0]
        processor = SabrProcessor(
            **base_args,
            audio_selection=audio_selector,
            video_selection=video_selector,
            video_id=example_video_id)
        processor.is_broadcast = False

        assert processor.client_abr_state.player_time_ms == 0

        audio_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=audio_format_id,
            mime_type='audio/mp4',
        )
        video_format_init_metadata = FormatInitializationMetadata(
            video_id=example_video_id,
            format_id=video_format_id,
            mime_type='video/mp4',
        )

        processor.process_format_initialization_metadata(audio_format_init_metadata)
        processor.process_format_initialization_metadata(video_format_init_metadata)

        sabr_seek = SabrSeek(
            seek_time_ticks=56000,
            timescale=10000,
        )

        with pytest.raises(SabrStreamError, match='Unexpected SABR Seek received for a VOD stream'):
            processor.process_sabr_seek(sabr_seek)


class TestMediaHeader:
    def test_media_header_init_segment(self, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_init_header(selector)

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        part = result.sabr_part
        # NOTE: duration fields not relevant for init segments.
        # Behavior can be considered undefined.
        assert part == MediaSegmentInitSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            player_time_ms=0,
            sequence_number=None,
            total_segments=5,
            is_init_segment=True,
            content_length=501,
            start_time_ms=0,
            duration_ms=0,
            duration_estimated=True,
            start_bytes=0,
        )
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment == Segment(
            format_id=selector.format_ids[0],
            is_init_segment=True,
            duration_ms=0,
            start_ms=0,
            start_data_range=0,
            sequence_number=None,
            content_length=501,
            content_length_estimated=False,
            initialized_format=processor.initialized_formats[str(selector.format_ids[0])],
            duration_estimated=True,
            consumed=False,
            received_data_length=0,
        )

    def test_media_header_segment(self, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        part = result.sabr_part
        assert part == MediaSegmentInitSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            player_time_ms=0,
            sequence_number=1,
            total_segments=5,
            is_init_segment=False,
            content_length=10000,
            start_time_ms=0,
            duration_ms=2300,
            start_bytes=502,
        )
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment == Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            duration_ms=2300,
            start_ms=0,
            start_data_range=502,
            sequence_number=1,
            content_length=10000,
            content_length_estimated=False,
            initialized_format=processor.initialized_formats[str(selector.format_ids[0])],
            duration_estimated=False,
            consumed=False,
            received_data_length=0,
        )

    def test_media_header_replay(self, base_args):
        # Should be able to replay a media header (e.g. request was retried)
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        result = processor.process_media_header(media_header)
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        segment = processor.partial_segments[media_header.header_id]
        processor.partial_segments.clear()

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        assert segment == processor.partial_segments[media_header.header_id]
        assert segment is not processor.partial_segments[media_header.header_id]

    def test_media_header_with_startms(self, base_args):
        # start_ms is provided instead of time_range in media header
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.start_ms = 1002
        media_header.time_range = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.start_time_ms == 1002
        assert processor.partial_segments[media_header.header_id].start_ms == 1002

    def test_media_header_with_time_range(self, base_args):
        # time_range is provided instead of start_ms in media header
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.time_range = TimeRange(start_ticks=10020, timescale=10000)
        media_header.start_ms = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.start_time_ms == 1002
        assert processor.partial_segments[media_header.header_id].start_ms == 1002

    def test_media_header_with_start_ms_and_time_range(self, base_args):
        # time_range and start_ms is provided; start_ms should take precedence
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.time_range = TimeRange(start_ticks=10020, timescale=10000)
        media_header.start_ms = 1004

        result = processor.process_media_header(media_header)

        assert result.sabr_part.start_time_ms == 1004
        assert processor.partial_segments[media_header.header_id].start_ms == 1004

    def test_media_header_duration_ms(self, base_args):
        # only duration_ms is provided in media header
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.duration_ms = 1002
        media_header.time_range = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.duration_ms == 1002
        assert processor.partial_segments[media_header.header_id].duration_ms == 1002

    def test_media_header_duration_ticks(self, base_args):
        # only duration_ticks is provided in media header
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.time_range = TimeRange(duration_ticks=10020, timescale=10000)
        media_header.duration_ms = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.duration_ms == 1002
        assert processor.partial_segments[media_header.header_id].duration_ms == 1002

    def test_media_header_duration_ms_and_ticks(self, base_args):
        # both duration_ms and duration_ticks are provided; duration_ms should take precedence
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.duration_ms = 1004
        media_header.time_range = TimeRange(duration_ticks=10020, timescale=10000)

        result = processor.process_media_header(media_header)

        assert result.sabr_part.duration_ms == 1004
        assert processor.partial_segments[media_header.header_id].duration_ms == 1004

    # init segment duration_ms default to 0 tested in test_media_header_init_segment

    def test_media_header_estimated_duration(self, base_args):
        # Should estimate the duration for broadcasts
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.duration_ms = None
        media_header.time_range = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.duration_ms == 4800  # 5 seconds minus tolerance
        assert result.sabr_part.duration_estimated is True
        assert processor.partial_segments[media_header.header_id].duration_ms == 4800
        assert processor.partial_segments[media_header.header_id].duration_estimated is True

    def test_media_header_prefer_actual_duration(self, base_args):
        # Should prefer actual duration over estimated duration
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.duration_ms = 6000

        result = processor.process_media_header(media_header)

        assert result.sabr_part.duration_ms == 6000
        assert result.sabr_part.duration_estimated is False
        assert processor.partial_segments[media_header.header_id].duration_ms == 6000
        assert processor.partial_segments[media_header.header_id].duration_estimated is False

    def test_media_header_estimated_content_length(self, base_args):
        # Should estimate the content length for livestreams
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        media_header.bitrate_bps = 45000
        media_header.duration_ms = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.content_length == 216000
        assert result.sabr_part.content_length_estimated is True
        assert processor.partial_segments[media_header.header_id].content_length == 216000
        assert processor.partial_segments[media_header.header_id].content_length_estimated is True

    def test_media_header_estimated_content_length_with_duration(self, base_args):
        # Should use actual duration over the estimated duration if available
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        media_header.bitrate_bps = 45000
        media_header.duration_ms = 6000

        result = processor.process_media_header(media_header)

        assert result.sabr_part.content_length == 270000
        assert result.sabr_part.content_length_estimated is True
        assert processor.partial_segments[media_header.header_id].content_length == 270000
        assert processor.partial_segments[media_header.header_id].content_length_estimated is True

    def test_media_header_content_length_provided(self, base_args):
        # Should not estimate content length if content_length is provided
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = 100000
        media_header.bitrate_bps = 45000
        media_header.duration_ms = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.content_length == 100000
        assert result.sabr_part.content_length_estimated is False
        assert processor.partial_segments[media_header.header_id].content_length == 100000
        assert processor.partial_segments[media_header.header_id].content_length_estimated is False

    def test_media_header_no_estimated_content_length(self, base_args):
        # Should not estimate content length if bitrate_bps is not available
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            broadcast_segment_target_duration_sec=5,
            broadcast_segment_target_duration_tolerance_ms=200,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        media_header.bitrate_bps = None
        media_header.duration_ms = None

        result = processor.process_media_header(media_header)

        assert result.sabr_part.content_length is None
        assert result.sabr_part.content_length_estimated is False
        assert processor.partial_segments[media_header.header_id].content_length is None
        assert processor.partial_segments[media_header.header_id].content_length_estimated is False

    def test_media_header_vod_no_estimated_content_length(self, base_args):
        # Should not estimate content length for vod streams
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        media_header.bitrate_bps = 45000

        result = processor.process_media_header(media_header)

        assert result.sabr_part.content_length is None
        assert result.sabr_part.content_length_estimated is False
        assert processor.partial_segments[media_header.header_id].content_length is None
        assert processor.partial_segments[media_header.header_id].content_length_estimated is False

    # Discard segment handling

    def test_discard_segment_initialized_format_discard(self, base_args):
        # Segment should be discarded if initialized format is marked as discard
        selector = make_selector('audio', discard_media=True)
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Clear consumed ranges. We want to also handle the case when we cannot mark the format as entirely consumed.
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.clear()
        media_header = make_media_header(selector, sequence_no=1)

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment.consumed is False

    def test_discard_segment_sequence_number_consumed(self, base_args):
        # Segment should be discarded if sequence number within a consumed range
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=4)
        # Simulate that the sequence number 1 has been consumed
        # Testing with multiple consumed ranges
        consumed_ranges = [
            ConsumedRange(
                start_time_ms=0,
                duration_ms=1000,
                start_sequence_number=1,
                end_sequence_number=2),
            ConsumedRange(
                start_time_ms=0,
                duration_ms=2000,
                start_sequence_number=3,
                end_sequence_number=6)]
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend(consumed_ranges)

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment.consumed is True

    def test_discard_segment_already_have_init_segment(self, base_args):
        # Segment should be discarded if already have init segment
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_init_header(selector)

        # Simulate that we already have an init segment for this format
        processor.initialized_formats[str(selector.format_ids[0])].init_segment = Segment(
            is_init_segment=True,
            format_id=selector.format_ids[0],
        )

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment.consumed is True

    def test_previous_ooo_initialized_format_discard(self, base_args):
        # Segment should be discarded if previous segment is not in order and initialized format is marked as discard
        # We are testing that it checks the InitializedFormat.discard flag
        # No error should be raised
        selector = make_selector('audio', discard_media=True)
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)

        # Simulate that the previous segment was not in order
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=10,
            consumed=False,
            initialized_format=initialized_format,
        )
        # Clear consumed ranges. We want to also handle the case when we cannot mark the format as entirely consumed.
        initialized_format.consumed_ranges.clear()

        result = processor.process_media_header(media_header)

        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        assert media_header.header_id in processor.partial_segments
        segment = processor.partial_segments[media_header.header_id]
        assert segment.consumed is False

    def test_media_header_no_video_id(self, base_args):
        # Media header does not have a video id, but processor does
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id='example_video_id',
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.video_id = None

        # Should not raise an error
        result = processor.process_media_header(media_header)
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_processor_no_video_id_media_header_has_video_id(self, base_args):
        # Processor does not have a video id, but media header does
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id=None,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.video_id = 'example_video_id'

        # Should not raise an error
        result = processor.process_media_header(media_header)
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_no_update_consumed_ranges(self, base_args):
        # Media Header should not update the consumed ranges. This is done on media end.
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        result = processor.process_media_header(media_header)
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        assert not processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges

    # Error scenarios

    def test_video_id_mismatch(self, base_args):
        # Media header has a different video id than the processor
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            video_id='example_video_id',
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.video_id = 'different_video_id'

        with pytest.raises(
            SabrStreamError,
            match='Received unexpected MediaHeader for video different_video_id \\(expecting example_video_id\\)',
        ):
            processor.process_media_header(media_header)

    def test_format_id_missing(self, base_args):
        # Media header does not have a format id
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.format_id = None

        with pytest.raises(SabrStreamError, match='FormatId not found in MediaHeader'):
            processor.process_media_header(media_header)

    def test_header_id_in_partial_segments(self, base_args):
        # Media header has a header_id that is already in partial_segments
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)

        processor.process_media_header(media_header)

        with pytest.raises(SabrStreamError, match='Header ID 0 already exists'):
            processor.process_media_header(media_header)

    def test_no_matching_initialized_format(self, base_args):
        # Media header has a format_id that does not match any initialized format
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        media_header = make_media_header(selector, sequence_no=1)

        with pytest.raises(SabrStreamError, match='Initialized format not found'):
            processor.process_media_header(media_header)

    def test_media_header_compression(self, base_args):
        # Media header has a compression algorithm
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.compression = CompressionAlgorithm.GZIP

        # should raise an error as unsupported
        with pytest.raises(SabrStreamError, match='Compression not supported in MediaHeader'):
            processor.process_media_header(media_header)

    def test_missing_sequence_number_not_init_segment(self, base_args):
        # Media header is not an init segment and does not have a sequence number
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=None)

        with pytest.raises(SabrStreamError, match='Sequence number not found in MediaHeader'):
            processor.process_media_header(media_header)

    def test_no_duration_ms(self, base_args):
        # Media header does not have a duration_ms or time_range with duration_ticks
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.duration_ms = None
        media_header.time_range = TimeRange(timescale=1000, start_ticks=0, duration_ticks=None)

        with pytest.raises(SabrStreamError, match='Cannot determine duration of segment 1'):
            processor.process_media_header(media_header)

    def test_segment_mismatch(self, base_args):
        # Media header segment does not match the current segment
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)

        # Simulate that the current segment is not in order
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=10,
            consumed=False,
            initialized_format=initialized_format,
        )

        # Mark segment 10 as buffered
        initialized_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=10,
                end_sequence_number=10,
                start_time_ms=2300,
                duration_ms=2300,
            ))

        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(media_header)
            assert exc_info.value.expected_sequence_number == 11
            assert exc_info.value.received_sequence_number == 1

    def test_multiple_consumed_ranges(self, base_args):
        # Allow next segment to be at the end of a chain of consumed ranges
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]

        # Previous segment was segment 3
        # (technically it should be at the end of a consumed range, but adjusting for external changes)
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=3,
            consumed=False,
            initialized_format=initialized_format,
        )

        # Simulate that segments 1-6 have been consumed in multiple ranges
        consumed_ranges = [
            ConsumedRange(
                start_time_ms=0,
                duration_ms=1000,
                start_sequence_number=1,
                end_sequence_number=2),
            ConsumedRange(
                start_time_ms=1000,
                duration_ms=2000,
                start_sequence_number=3,
                end_sequence_number=4),
            ConsumedRange(
                start_time_ms=3000,
                duration_ms=2000,
                start_sequence_number=5,
                end_sequence_number=6),

            # Next expected segment is 7

            # Also mark segment 9 as consumed to create a gap
            ConsumedRange(
                start_time_ms=7000,
                duration_ms=2000,
                start_sequence_number=9,
                end_sequence_number=9),
        ]

        initialized_format.consumed_ranges.extend(consumed_ranges)

        # Segment 4 should be ignored as already consumed
        result = processor.process_media_header(make_media_header(selector, sequence_no=4))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        processor.partial_segments.clear()

        # Segment 7 should be accepted
        result = processor.process_media_header(make_media_header(selector, sequence_no=7))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        processor.partial_segments.clear()

        # Segment 8 should not be accepted
        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=8))
        assert exc_info.value.expected_sequence_number == 7
        assert exc_info.value.received_sequence_number == 8
        processor.partial_segments.clear()

        # Segment 10 should not be accepted (until segment 7+8 are processed)
        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=10))
        assert exc_info.value.expected_sequence_number == 7
        assert exc_info.value.received_sequence_number == 10

        # Consumed segments in the same chain BEFORE the previous segment should be accepted (and ignored)
        for seq_no in [1, 2, 3]:
            result = processor.process_media_header(make_media_header(selector, sequence_no=seq_no))
            assert isinstance(result, ProcessMediaHeaderResult)
            assert result.sabr_part is None
            processor.partial_segments.clear()

    def test_multiple_consumed_ranges_previous_segment_consumed(self, base_args):
        # Allow next segment to be at the end of a chain of consumed ranges even if previous segment is consumed
        # (similar to above)
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]

        # Previous segment was segment 4 and consumed
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=4,
            consumed=True,
            initialized_format=initialized_format,
        )

        # Simulate that segments 1-6 have been consumed in multiple ranges
        consumed_ranges = [
            ConsumedRange(
                start_time_ms=0,
                duration_ms=1000,
                start_sequence_number=1,
                end_sequence_number=2),
            ConsumedRange(
                start_time_ms=1000,
                duration_ms=2000,
                start_sequence_number=3,
                end_sequence_number=4),
            ConsumedRange(
                start_time_ms=3000,
                duration_ms=2000,
                start_sequence_number=5,
                end_sequence_number=6),
        ]

        initialized_format.consumed_ranges.extend(consumed_ranges)

        # Segment 5 should be ignored as already consumed
        result = processor.process_media_header(make_media_header(selector, sequence_no=5))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None
        processor.partial_segments.clear()

        # Segment 7 should be accepted
        result = processor.process_media_header(make_media_header(selector, sequence_no=7))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)
        processor.partial_segments.clear()

        # Segment 8 should not be accepted
        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=8))
        assert exc_info.value.expected_sequence_number == 7
        assert exc_info.value.received_sequence_number == 8
        processor.partial_segments.clear()

        # Segment 10 should not be accepted (until segment 7+8 are processed)
        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=10))
        assert exc_info.value.expected_sequence_number == 7
        assert exc_info.value.received_sequence_number == 10

        # Consumed segments in the same chain BEFORE the previous segment should be accepted (and ignored)
        for seq_no in [1, 2, 3]:
            result = processor.process_media_header(make_media_header(selector, sequence_no=seq_no))
            assert isinstance(result, ProcessMediaHeaderResult)
            assert result.sabr_part is None
            processor.partial_segments.clear()

    def test_error_on_mismatch_consumed_segment_before_previous(self, base_args):
        # Should raise mismatch error if:
        # 1. Previous segment is consumed
        # 2. New segment is also consumed
        # 3. New segment is before previous segment (out of order) and not in the same consumed range chain

        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Simulate that the previous segment was consumed
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=5,
            consumed=True,
            initialized_format=initialized_format,
        )
        # Mark segment 3 and 5 as consumed
        initialized_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=3,
                end_sequence_number=3,
                start_time_ms=0,
                duration_ms=2300,
            ))
        initialized_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=5,
                end_sequence_number=5,
                start_time_ms=4600,
                duration_ms=2300,
            ))

        with pytest.raises(UnexpectedConsumedMediaSegment, match=r''
                           r'Unexpected consumed segment received for format FormatId\(itag=140, lmt=None, xtags=None\): '
                           r'sequence number 3 \(not in expected consumed range\)') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=3))
        assert exc_info.value.sequence_number == 3

        # Check we didn't process segment 3
        assert not any(seg.sequence_number == 3 for seg in processor.partial_segments.values())

        # Segment 5 should be accepted as it was already accepted
        result = processor.process_media_header(make_media_header(selector, sequence_no=5))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

    def test_error_on_mismatch_consumed_segment_after_previous(self, base_args):
        # Should raise mismatch error if:
        # 1. Previous segment is consumed
        # 2. New segment is also consumed
        # 3. New segment is after previous segment (out of order) and not in the same consumed range chain
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Simulate that the previous segment was consumed
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=5,
            consumed=True,
            initialized_format=initialized_format,
        )
        # Mark segment 7 and 5 as consumed
        initialized_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=7,
                end_sequence_number=7,
                start_time_ms=9200,
                duration_ms=2300,
            ))
        initialized_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=5,
                end_sequence_number=5,
                start_time_ms=4600,
                duration_ms=2300,
            ))

        with pytest.raises(UnexpectedConsumedMediaSegment, match=r''
                           r'Unexpected consumed segment received for format FormatId\(itag=140, lmt=None, xtags=None\): '
                           r'sequence number 7 \(not in expected consumed range\)') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=7))
        assert exc_info.value.sequence_number == 7

        # Check we didn't process segment 7
        assert not any(seg.sequence_number == 7 for seg in processor.partial_segments.values())

        # Segment 5 should be accepted as it was already accepted
        result = processor.process_media_header(make_media_header(selector, sequence_no=5))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

    def test_error_mismatch_not_start_at_expected(self, base_args):
        # Should raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. player_time_ms is 0
        # 3. vod
        # 4. New segment sequence number is not 1
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=2))
        assert exc_info.value.expected_sequence_number == 1
        assert exc_info.value.received_sequence_number == 2

    def test_no_error_mismatch_not_start_at_expected_consumed(self, base_args):
        # Same as above, but the first segment is already consumed
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. player_time_ms is 0
        # 3. vod
        # 4. New segment sequence number is not 1
        # 5. First segment is already consumed
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Mark segment 1-2 as consumed (multiple consumed ranges to ensure checking the chain)
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=1,
                start_time_ms=0,
                duration_ms=2300,
            ),
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=2,
                start_time_ms=2300,
                duration_ms=2300),
        ])
        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=3))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_error_mismatch_not_start_at_expected_consumed_before(self, base_args):
        # First couple segment are already consumed
        # Should raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. expected segment start is after consumed segments
        # 3. vod
        # 4. Expected start segment is NOT consumed
        # 5. New segment sequence number is AFTER the expected segment start
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )

        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Mark segment 1-2 as consumed (multiple consumed ranges to ensure checking the chain)
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=1,
                start_time_ms=0,
                duration_ms=2300,
            ),
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=2,
                start_time_ms=2300,
                duration_ms=2300),
        ])
        # Set the expected start segment to 3
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.expected_start_sequence_number = 3

        with pytest.raises(MediaSegmentMismatchError, match='Segment sequence number mismatch') as exc_info:
            processor.process_media_header(make_media_header(selector, sequence_no=4))
        assert exc_info.value.expected_sequence_number == 3
        assert exc_info.value.received_sequence_number == 4

    def test_no_error_mismatch_not_start_at_expected_consumed_before(self, base_args):
        # First couple segment are already consumed
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. expected segment start is after consumed segments
        # 3. vod
        # 4. Expected start segment is NOT consumed
        # 5. New segment sequence number is the expected segment start
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )

        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Mark segment 1-2 as consumed (multiple consumed ranges to ensure checking the chain)
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=1,
                start_time_ms=0,
                duration_ms=2300,
            ),
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=2,
                start_time_ms=2300,
                duration_ms=2300),
        ])
        # Set the expected start segment to 3
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.expected_start_sequence_number = 3

        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=3))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_no_error_mismatch_consumed_segment_before_expected_start(self, base_args):
        # First couple segment are already consumed
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. expected segment start is after consumed segments
        # 3. vod
        # 4. Expected start segment is NOT consumed
        # 5. New segment sequence number one of the already consumed segments before expected start
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Mark segment 1-2 as consumed (multiple consumed ranges to ensure checking the chain)
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=1,
                start_time_ms=0,
                duration_ms=2300,
            ),
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=2,
                start_time_ms=2300,
                duration_ms=2300),
        ])
        # Set the expected start segment to 3
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.expected_start_sequence_number = 3
        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=1))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

    def test_no_error_mismatch_consumed_segment_before_consumed_expected_start(self, base_args):
        # First couple segment are already consumed
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. expected segment start is after consumed segments
        # 3. vod
        # 4. Expected start segment IS consumed
        # 5. New segment sequence number one of the already consumed segments before expected start
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Mark segment 1-3 as consumed (multiple consumed ranges to ensure checking the chain)
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.extend([
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=1,
                start_time_ms=0,
                duration_ms=2300,
            ),
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=3,
                start_time_ms=2300,
                duration_ms=4600),
        ])
        # Set the expected start segment to 3
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.expected_start_sequence_number = 3

        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=1))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

        processor.partial_segments.clear()

        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=2))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

        processor.partial_segments.clear()

        # Allow segment 3 (expected start) as well
        result = processor.process_media_header(make_media_header(selector, sequence_no=3))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

        processor.partial_segments.clear()

        # And should allow segment 4 as the expected start
        result = processor.process_media_header(make_media_header(selector, sequence_no=4))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

        processor.partial_segments.clear()

    def test_no_error_mismatch_segment_consumed_unbounded(self, base_args):
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. No expected segment start
        # 3. vod
        # 4. New segment sequence number is not 1 and already consumed
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            start_time_ms=2000,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 2000
        # Mark segment 2 as consumed
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=2,
                end_sequence_number=2,
                start_time_ms=0,
                duration_ms=2300,
            ),
        )
        assert processor.initialized_formats[str(selector.format_ids[0])].expected_start_sequence_number is None
        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=2))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert result.sabr_part is None

    def test_no_error_mismatch_not_start_at_one_live(self, base_args):
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. player_time_ms is 0
        # 3. live
        # 4. New segment sequence number is not 1
        # Note: usually if live and segments are not starting at 0,
        # player_time_ms would have been seeked to a later time
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        assert processor.client_abr_state.player_time_ms == 0
        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=2))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_no_error_mismatch_not_start_at_one_post_live(self, base_args):
        # Should NOT raise mismatch error if:
        # 1. Previous segment does not exist
        # 2. player_time_ms is 0
        # 3. post-live
        # 4. New segment sequence number is not 1
        # Note: usually if live and segments are not starting at 0,
        # player_time_ms would have been seeked to a later time
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
            post_live=True,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Simulate player time progressed
        assert processor.client_abr_state.player_time_ms == 0
        # Should not raise an error
        result = processor.process_media_header(make_media_header(selector, sequence_no=2))
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

    def test_error_previous_segment_not_consumed(self, base_args):
        # Should raise an error if previous segment is not in consumed ranges
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        # Simulate that the previous segment was not consumed and not in order
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.previous_segment = Segment(
            format_id=selector.format_ids[0],
            is_init_segment=False,
            sequence_number=1,
            consumed=False,
            initialized_format=initialized_format,
        )

        with pytest.raises(SabrStreamError, match='Previous segment not part of any consumed range'):
            processor.process_media_header(make_media_header(selector, sequence_no=2))

    def test_error_new_segment_before_previous_complete(self, base_args):
        # Should raise an error if a new segment is started before the previous one is complete
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        # Start first segment for the format
        media_header = make_media_header(selector, sequence_no=1, header_id=0)
        result = processor.process_media_header(media_header)
        assert isinstance(result, ProcessMediaHeaderResult)
        assert isinstance(result.sabr_part, MediaSegmentInitSabrPart)

        # Now start a new segment before completing the previous one
        new_media_header = make_media_header(selector, sequence_no=2, header_id=1)
        with pytest.raises(SabrStreamError, match=r'Partial segment already exists for format FormatId\(itag=140, lmt=None, xtags=None\)'):
            processor.process_media_header(new_media_header)


class TestMedia:
    def test_valid_media_parts(self, base_args):
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )

        example_payload = b'example-data'
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = len(example_payload)
        processor.process_media_header(media_header)

        result = processor.process_media(
            header_id=media_header.header_id,
            content_length=media_header.content_length,
            data=io.BytesIO(example_payload))

        assert isinstance(result, ProcessMediaResult)
        assert isinstance(result.sabr_part, MediaSegmentDataSabrPart)
        assert isinstance(result.sabr_part.data, io.BufferedIOBase)
        assert result.sabr_part.data.read() == example_payload
        result.sabr_part.data = b''  # allow comparison
        assert result.sabr_part == MediaSegmentDataSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=1,
            is_init_segment=False,
            total_segments=fim.total_segments,
            data=b'',
            content_length=len(example_payload),
            segment_start_bytes=0,
        )
        assert processor.partial_segments[media_header.header_id].received_data_length == len(example_payload)

        # Subsequent call should increment received data length
        result = processor.process_media(
            header_id=media_header.header_id,
            content_length=media_header.content_length,
            data=io.BytesIO(example_payload))

        assert isinstance(result, ProcessMediaResult)
        assert isinstance(result.sabr_part, MediaSegmentDataSabrPart)
        assert isinstance(result.sabr_part.data, io.BufferedIOBase)
        assert result.sabr_part.data.read() == example_payload
        result.sabr_part.data = b''
        assert result.sabr_part == MediaSegmentDataSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=1,
            is_init_segment=False,
            total_segments=fim.total_segments,
            data=b'',
            content_length=len(example_payload),
            segment_start_bytes=len(example_payload),
        )
        assert processor.partial_segments[media_header.header_id].received_data_length == len(example_payload) * 2

    def test_no_matching_partial_segment(self, base_args):
        # Should raise an error if no matching partial segment found
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        with pytest.raises(SabrStreamError, match='Header ID 12345 not found in partial segments'):
            processor.process_media(
                header_id=12345,  # Non-existent header ID
                content_length=100,
                data=io.BytesIO(b'example-data'),
            )

    def test_discarded_partial_segment(self, base_args):
        # Should ignore the media part if the segment is marked as discard
        selector = make_selector('audio', discard_media=True)
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        example_payload = b'example-data'
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = len(example_payload)
        processor.process_media_header(media_header)

        result = processor.process_media(
            header_id=media_header.header_id,
            content_length=media_header.content_length,
            data=io.BytesIO(example_payload))

        assert isinstance(result, ProcessMediaResult)
        assert result.sabr_part is None
        assert processor.partial_segments[media_header.header_id].received_data_length == len(example_payload)

    def test_consumed_partial_segment(self, base_args):
        # Should ignore the media part if the segment is marked as consumed
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        example_payload = b'example-data'
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = len(example_payload)
        processor.process_media_header(media_header)
        # Mark segment as consumed
        processor.partial_segments[media_header.header_id].consumed = True

        result = processor.process_media(
            header_id=media_header.header_id,
            content_length=media_header.content_length,
            data=io.BytesIO(example_payload))

        assert isinstance(result, ProcessMediaResult)
        assert result.sabr_part is None
        assert processor.partial_segments[media_header.header_id].received_data_length == len(example_payload)

    def test_valid_init_segment(self, base_args):
        # Should process init segment correctly and report as such
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        example_payload = b'example-init-data'
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_init_header(selector)
        processor.process_media_header(media_header)

        result = processor.process_media(
            header_id=media_header.header_id,
            content_length=len(example_payload),
            data=io.BytesIO(example_payload))

        assert isinstance(result, ProcessMediaResult)
        assert isinstance(result.sabr_part, MediaSegmentDataSabrPart)
        assert isinstance(result.sabr_part.data, io.BufferedIOBase)
        assert result.sabr_part.data.read() == example_payload
        result.sabr_part.data = b''
        assert result.sabr_part == MediaSegmentDataSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=None,
            is_init_segment=True,  # Init segment should be True
            total_segments=fim.total_segments,
            data=b'',
            content_length=len(example_payload),
            segment_start_bytes=0,
        )
        assert processor.partial_segments[media_header.header_id].received_data_length == len(example_payload)


class TestMediaEnd:

    def test_init_segment_media_end(self, base_args):
        # Should process media end for init segment
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_init_header(selector)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-init-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert result.sabr_part == MediaSegmentEndSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=None,
            is_init_segment=True,
            total_segments=fim.total_segments,
        )
        assert result.is_new_segment is True
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is segment
        assert init_format.previous_segment is None
        assert not init_format.consumed_ranges

    def test_media_segment_media_end(self, base_args):
        # Should process media end for a regular media segment
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert result.sabr_part == MediaSegmentEndSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=1,
            is_init_segment=False,
            total_segments=fim.total_segments,
        )
        assert result.is_new_segment is True
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is None
        assert init_format.previous_segment is segment
        assert len(init_format.consumed_ranges) == 1
        assert init_format.consumed_ranges[0] == ConsumedRange(
            start_sequence_number=1,
            end_sequence_number=1,
            start_time_ms=media_header.start_ms,
            duration_ms=media_header.duration_ms,
        )

    def test_media_segment_update_consumed_range(self, base_args):
        # Should update an existing consumed range the segment belongs to (at the end of)
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        init_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=3,
                start_time_ms=20,
                duration_ms=3000))
        # Unrelated consumed range
        init_format.consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=6,
                end_sequence_number=10,
                start_time_ms=6000,
                duration_ms=3000))

        media_header = make_media_header(selector, sequence_no=4)
        media_header.start_ms = 3021
        media_header.duration_ms = 1050
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert result.sabr_part == MediaSegmentEndSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=4,
            is_init_segment=False,
            total_segments=fim.total_segments,
        )
        assert result.is_new_segment is True
        assert len(init_format.consumed_ranges) == 2
        assert init_format.consumed_ranges[0] == ConsumedRange(
            start_sequence_number=1,
            end_sequence_number=4,
            start_time_ms=20,
            duration_ms=4051,
        )
        assert init_format.consumed_ranges[1] == ConsumedRange(
            start_sequence_number=6,
            end_sequence_number=10,
            start_time_ms=6000,
            duration_ms=3000,
        )
        assert init_format.previous_segment is segment

    def test_media_segment_discard(self, base_args):
        # Should discard the segment if it is marked as discard. Consumed ranges should be updated.
        selector = make_selector('audio', discard_media=True)
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Clear consumed ranges. We want to also handle the case when we cannot mark the format as entirely consumed.
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.clear()
        media_header = make_media_header(selector, sequence_no=1)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert result.sabr_part is None
        # New segment created, but discarded. Not previously consumed.
        assert result.is_new_segment is True
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is None
        assert init_format.previous_segment is segment
        assert len(init_format.consumed_ranges) == 1

    def test_init_segment_discard(self, base_args):
        # Should discard the init segment if it is marked as discard.
        selector = make_selector('audio', discard_media=True)
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        # Clear consumed ranges. We want to also handle the case when we cannot mark the format as entirely consumed.
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.clear()
        media_header = make_init_header(selector)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-init-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert result.sabr_part is None
        # New segment created, but discarded. Not previously consumed.
        assert result.is_new_segment is True
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is segment
        assert init_format.previous_segment is None
        assert len(init_format.consumed_ranges) == 0

    def test_media_segment_consumed(self, base_args):
        # Should mark the segment as consumed (and discard) if it is already in consumed ranges
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        # Simulate that the segment is already consumed
        processor.initialized_formats[str(selector.format_ids[0])].consumed_ranges.append(
            ConsumedRange(
                start_sequence_number=1,
                end_sequence_number=2,
                start_time_ms=media_header.start_ms,
                duration_ms=media_header.duration_ms + 500,
            ))
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert result.sabr_part is None
        assert result.is_new_segment is False
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is None
        assert init_format.previous_segment is segment
        assert len(init_format.consumed_ranges) == 1
        assert init_format.consumed_ranges[0] == ConsumedRange(
            start_sequence_number=1,
            end_sequence_number=2,
            start_time_ms=media_header.start_ms,
            duration_ms=media_header.duration_ms + 500,
        )

    def test_init_segment_consumed(self, base_args):
        # Should mark the init segment as consumed (and discard) if already seen init segment
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_init_header(selector)
        # Simulate that the init segment is already consumed
        initialized_format = processor.initialized_formats[str(selector.format_ids[0])]
        initialized_format.init_segment = Segment(
            is_init_segment=True,
            format_id=selector.format_ids[0],
            sequence_number=None,
            initialized_format=initialized_format,
        )
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-init-data'))
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert result.sabr_part is None
        assert result.is_new_segment is False
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is segment  # xxx: Should we be taking the new init segment we discarded?
        assert init_format.previous_segment is None
        assert len(init_format.consumed_ranges) == 0

    def test_media_end_no_content_length(self, base_args):
        # Should not raise an error if segment does not have a content length
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, 500, io.BytesIO(b'example-data'))

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)

    def test_media_end_no_partial_segment(self, base_args):
        # Should raise an error if no partial segment found for the header_id
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)

        with pytest.raises(SabrStreamError, match='Header ID 12345 not found in partial segments'):
            processor.process_media_end(12345)

    def test_content_length_mismatch(self, base_args):
        # Should raise an error if content length does not match the expected length
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        processor.process_media_header(media_header)

        with pytest.raises(SabrStreamError, match='Content length mismatch'):
            processor.process_media_end(media_header.header_id)

        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is None
        assert init_format.previous_segment is None

    def test_estimated_content_length_mismatch(self, base_args, logger):
        # Should not raise an error if estimated content length does not match, rather log in trace
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        processor.is_broadcast = True
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        media_header = make_media_header(selector, sequence_no=1)
        media_header.content_length = None
        media_header.bitrate_bps = 1000000
        media_header.duration_ms = 4000
        processor.process_media_header(media_header)
        processor.process_media(
            media_header.header_id,
            content_length=500,  # Mismatch between what is estimated
            data=io.BytesIO(b'example-data'),
        )
        segment = processor.partial_segments[media_header.header_id]

        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert result.sabr_part == MediaSegmentEndSabrPart(
            format_selector=selector,
            format_id=selector.format_ids[0],
            sequence_number=1,
            is_init_segment=False,
            total_segments=fim.total_segments,
        )
        assert result.is_new_segment is True
        assert media_header.header_id not in processor.partial_segments
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        assert init_format.init_segment is None
        assert init_format.previous_segment is segment
        assert init_format.previous_segment.content_length_estimated is True
        assert init_format.previous_segment.content_length == 4000000
        assert init_format.previous_segment.received_data_length == 500
        logger.trace.assert_called_with(
            f'Content length for {segment.format_id} (sequence 1) was estimated, '
            f'estimated {segment.content_length} bytes, got {segment.received_data_length} bytes')

    def test_clear_seek_ms(self, base_args):
        # Should clear seek_ms on media end
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        init_format.seek_ms = 5000  # Simulate a seek

        media_header = make_media_header(selector, sequence_no=1)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-data'))

        assert init_format.seek_ms == 5000
        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert init_format.seek_ms is None

    def test_not_clear_seek_ms_on_init_seg(self, base_args):
        # Should not clear seek_ms on init segment media end
        selector = make_selector('audio')
        processor = SabrProcessor(
            **base_args,
            audio_selection=selector,
        )
        fim = make_format_im(selector)
        processor.process_format_initialization_metadata(fim)
        init_format = processor.initialized_formats[str(selector.format_ids[0])]
        init_format.seek_ms = 5000  # Simulate a seek

        media_header = make_init_header(selector)
        processor.process_media_header(media_header)
        processor.process_media(media_header.header_id, media_header.content_length, io.BytesIO(b'example-init-data'))

        assert init_format.seek_ms == 5000
        result = processor.process_media_end(media_header.header_id)

        assert isinstance(result, ProcessMediaEndResult)
        assert isinstance(result.sabr_part, MediaSegmentEndSabrPart)
        assert init_format.seek_ms == 5000
