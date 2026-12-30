from __future__ import annotations
import io
import protobug
from yt_dlp.extractor.youtube._streaming.ump import UMPPart, UMPPartId

from test.test_sabr.test_stream.helpers import (
    DEFAULT_NUM_AUDIO_SEGMENTS,
    DEFAULT_NUM_VIDEO_SEGMENTS,
    assert_media_sequence_in_order,
    AdWaitAVProfile,
    SabrContextSendingPolicyAVProfile,
    mock_time,
    setup_sabr_stream_av,
    LiveAVProfile,
    VALID_LIVE_URL,
    collect_parts,
)

from yt_dlp.extractor.youtube._proto.videostreaming import (
    SabrContext,
    Cuepoint,
    CuepointType,
    AdState,
    SsapPlaybackInfo,
    SabrSeek,
    TimeRange,
)
from yt_dlp.extractor.youtube._proto.videostreaming.cuepoint_list import CuepointInfo, CuepointEvent, TrackType, CuepointList


@mock_time
def test_ad_wait(logger, client_info):
    # Should send back SabrContextUpdate and wait the specified time in the next request policy
    sabr_stream, rh, selectors = setup_sabr_stream_av(
        sabr_response_processor=AdWaitAVProfile(),
        client_info=client_info,
        logger=logger,
    )
    audio_selector, video_selector = selectors

    parts = collect_parts(sabr_stream)
    assert_media_sequence_in_order(parts, audio_selector, DEFAULT_NUM_AUDIO_SEGMENTS + 1)
    assert_media_sequence_in_order(parts, video_selector, DEFAULT_NUM_VIDEO_SEGMENTS + 1)

    # Second request should be sending the ad wait sabr context update
    ad_wait_request_vpabr = rh.request_history[1].vpabr
    assert len(ad_wait_request_vpabr.streamer_context.sabr_contexts) == 1
    assert ad_wait_request_vpabr.streamer_context.sabr_contexts[0] == SabrContext(
        type=AdWaitAVProfile.CONTEXT_UPDATE_TYPE,
        value=AdWaitAVProfile.CONTEXT_UPDATE_DATA,
    )

    # SabrStream rounds up the wait time to nearest second
    logger.info.assert_any_call('Sleeping 1.00 seconds as required by the server')

    assert AdWaitAVProfile.CONTEXT_UPDATE_TYPE in sabr_stream.processor.sabr_context_updates
    assert sabr_stream.processor.sabr_context_updates[5].value == AdWaitAVProfile.CONTEXT_UPDATE_DATA
    assert sabr_stream.processor.sabr_context_updates[5].scope >= AdWaitAVProfile.CONTEXT_UPDATE_SCOPE
    assert AdWaitAVProfile.CONTEXT_UPDATE_TYPE in sabr_stream.processor.sabr_contexts_to_send

    stats_str = sabr_stream.create_stats_str()
    assert 'cu:[5]' in stats_str


def test_sending_policy(logger, client_info):
    # Should respect the sending policy part to update sabr context state
    sabr_stream, rh, selectors = setup_sabr_stream_av(
        sabr_response_processor=SabrContextSendingPolicyAVProfile(),
        client_info=client_info,
        logger=logger,
    )
    audio_selector, video_selector = selectors
    parts = collect_parts(sabr_stream)
    assert_media_sequence_in_order(parts, audio_selector, DEFAULT_NUM_AUDIO_SEGMENTS + 1)
    assert_media_sequence_in_order(parts, video_selector, DEFAULT_NUM_VIDEO_SEGMENTS + 1)

    context_update_type = SabrContextSendingPolicyAVProfile.CONTEXT_UPDATE_TYPE

    # Request should include the sabr context update
    added_request_vpabr = rh.request_history[SabrContextSendingPolicyAVProfile.REQUEST_ADD_CONTEXT_UPDATE].vpabr
    assert len(added_request_vpabr.streamer_context.sabr_contexts) == 1
    assert added_request_vpabr.streamer_context.sabr_contexts[0] == SabrContext(
        type=context_update_type,
        value=SabrContextSendingPolicyAVProfile.CONTEXT_UPDATE_DATA,
    )

    # Later request should remove it as per the policy that was sent by the server
    removed_request_vpabr = rh.request_history[
        SabrContextSendingPolicyAVProfile.REQUEST_DISABLE_CONTEXT_UPDATE].vpabr
    assert len(removed_request_vpabr.streamer_context.sabr_contexts) == 0

    # Should still be stored in the processor but not sent
    assert context_update_type in sabr_stream.processor.sabr_context_updates
    assert sabr_stream.processor.sabr_context_updates[
        context_update_type].value == SabrContextSendingPolicyAVProfile.CONTEXT_UPDATE_DATA
    assert sabr_stream.processor.sabr_context_updates[
        context_update_type].scope >= SabrContextSendingPolicyAVProfile.CONTEXT_UPDATE_SCOPE

    logger.debug.assert_any_call(f'Server requested to disable SABR Context Update for type {context_update_type}')

    assert len(sabr_stream.processor.sabr_contexts_to_send) == 0


def generate_cuepoint_info(identifier, event, track_type, duration_ms=None, start_time_ms=None):
    time_range = None
    if start_time_ms is not None:
        time_range = TimeRange(start_ticks=start_time_ms, timescale=1000)
    return CuepointInfo(
        cuepoint=Cuepoint(
            type=CuepointType.AD,
            event=event,
            identifier=identifier,
            total_duration_sec=float(duration_ms // 1000) if duration_ms else None),
        track_type=track_type,
        time_range=time_range,
    )


class TestLiveCuepointAds:

    @mock_time
    def test_cuepoint_identifier_states(self, logger, client_info):
        # Should send cuepoint identifiers during the applicable states
        identifier = 'test_identifier'
        cuepoints = {
            1: [
                generate_cuepoint_info(identifier, CuepointEvent.PREDICT_START, track_type=TrackType.AUDIO),
                generate_cuepoint_info(identifier, CuepointEvent.PREDICT_START, track_type=TrackType.VIDEO),
            ],
            2: [
                generate_cuepoint_info(identifier, CuepointEvent.START, track_type=TrackType.AUDIO),
                generate_cuepoint_info(identifier, CuepointEvent.START, track_type=TrackType.VIDEO),
            ],
            # should continue to send if cuepoint_info not provided
            4: [
                generate_cuepoint_info(identifier, CuepointEvent.CONTINUE, track_type=TrackType.AUDIO),
                generate_cuepoint_info(identifier, CuepointEvent.CONTINUE, track_type=TrackType.VIDEO),
            ],
            5: [
                generate_cuepoint_info(identifier, CuepointEvent.INSERTION, track_type=TrackType.AUDIO),
                generate_cuepoint_info(identifier, CuepointEvent.INSERTION, track_type=TrackType.VIDEO),
            ],
            6: [
                generate_cuepoint_info(identifier, CuepointEvent.STOP, track_type=TrackType.AUDIO),
                generate_cuepoint_info(identifier, CuepointEvent.STOP, track_type=TrackType.VIDEO),
            ],
        }

        def insert_cuepoints(parts, vpabr, url, request_number):
            if request_number in cuepoints:
                for cuepoint_info in cuepoints[request_number]:
                    payload = protobug.dumps(CuepointList(ssap_infos=[cuepoint_info]))
                    parts.append(
                        UMPPart(
                            part_id=UMPPartId.CUEPOINT_LIST,
                            data=io.BytesIO(payload),
                            size=len(payload),
                        ),
                    )
            return parts

        total_segments = 10
        segment_target_duration_ms = 2000
        dvr_segments = 9
        profile = LiveAVProfile({
            'total_segments': total_segments,
            'segment_target_duration_ms': segment_target_duration_ms,
            'dvr_segments': dvr_segments,
            'custom_parts_function': insert_cuepoints,
        })

        sabr_stream, rh, selectors = setup_sabr_stream_av(
            sabr_response_processor=profile,
            client_info=client_info,
            logger=logger,
            url=VALID_LIVE_URL,
            broadcast_segment_target_duration_sec=segment_target_duration_ms // 1000,
        )

        audio_selector, video_selector = selectors

        parts = collect_parts(sabr_stream)
        assert_media_sequence_in_order(parts, audio_selector, total_segments)
        assert_media_sequence_in_order(parts, video_selector, total_segments)

        # First request should not include cuepoint identifier
        first_request_vpabr = rh.request_history[0].vpabr
        assert len(first_request_vpabr.ssap_playback_infos) == 0

        # Requests 2-5 should include the cuepoint identifier in the sabr context
        for request_number in range(2, 6):
            request_vpabr = rh.request_history[request_number].vpabr
            assert len(request_vpabr.ssap_playback_infos) == 1
            assert isinstance(request_vpabr.ssap_playback_infos[0], SsapPlaybackInfo)
            assert request_vpabr.ssap_playback_infos[0].cuepoint_id == identifier
            assert request_vpabr.ssap_playback_infos[0].state == AdState.RATECONTROL_CLIENT

        # Request 5 and onwards should not include the cuepoint identifier
        for request in rh.request_history[6:]:
            assert len(request.vpabr.ssap_playback_infos) == 0

        # Check one of the SABR State logs includes the SSAP playback info count.
        assert any(
            'ssap:1' in call.args[0] for call in logger.debug.call_args_list
            if 'SABR State' in call.args[0])

    @mock_time
    def test_clear_cuepoint_on_sabr_seek(self, logger, client_info):
        # Should clear cuepoint identifier on seek

        total_segments = 10
        segment_target_duration_ms = 2000

        identifier = 'test_identifier'

        seek_ms = segment_target_duration_ms * 4

        def insert_cuepoints_and_seek(parts, vpabr, url, request_number):

            if request_number == 1:
                payload = protobug.dumps(CuepointList(
                    ssap_infos=[generate_cuepoint_info(identifier, CuepointEvent.START, track_type=TrackType.AUDIO)]))
                parts.append(
                    UMPPart(
                        part_id=UMPPartId.CUEPOINT_LIST,
                        data=io.BytesIO(payload),
                        size=len(payload),
                    ),
                )

            if request_number == 2:
                sabr_seek = protobug.dumps(SabrSeek(
                    seek_time_ticks=seek_ms,
                    timescale=1000,
                ))
                parts.append(UMPPart(
                    part_id=UMPPartId.SABR_SEEK,
                    size=len(sabr_seek),
                    data=io.BytesIO(sabr_seek),
                ))
            return parts

        profile = LiveAVProfile({
            'total_segments': total_segments,
            'segment_target_duration_ms': segment_target_duration_ms,
            'dvr_segments': 9,
            'custom_parts_function': insert_cuepoints_and_seek,
        })

        sabr_stream, rh, _ = setup_sabr_stream_av(
            sabr_response_processor=profile,
            client_info=client_info,
            logger=logger,
            url=VALID_LIVE_URL,
            broadcast_segment_target_duration_sec=segment_target_duration_ms // 1000,
        )

        collect_parts(sabr_stream)

        # First request should not include cuepoint identifier
        first_request_vpabr = rh.request_history[0].vpabr
        assert len(first_request_vpabr.ssap_playback_infos) == 0

        # Second request should include the cuepoint identifier in the sabr context
        second_request_vpabr = rh.request_history[1].vpabr
        assert len(second_request_vpabr.ssap_playback_infos) == 1
        assert isinstance(second_request_vpabr.ssap_playback_infos[0], SsapPlaybackInfo)
        assert second_request_vpabr.ssap_playback_infos[0].cuepoint_id == identifier
        assert second_request_vpabr.ssap_playback_infos[0].state == AdState.RATECONTROL_CLIENT

        # Third request should be after the seek and should not include the cuepoint identifier
        third_request_vpabr = rh.request_history[2].vpabr
        assert len(third_request_vpabr.ssap_playback_infos) == 0
        assert third_request_vpabr.client_abr_state.player_time_ms == seek_ms

        # All following requests should also not include the cuepoint identifier
        for request in rh.request_history[3:]:
            assert len(request.vpabr.ssap_playback_infos) == 0

    @mock_time
    def test_clear_expired_ssap_playback_infos_after_response(self, logger, client_info):
        total_segments = 20
        segment_target_duration_ms = 2000

        # should stick around
        active_cuepoint = generate_cuepoint_info(
            'active_identifier', CuepointEvent.START, track_type=TrackType.AUDIO,
            start_time_ms=0, duration_ms=total_segments * segment_target_duration_ms)

        # should expire after its end time plus the SSAP retention period
        inactive_cuepoint = generate_cuepoint_info(
            'inactive_identifier', CuepointEvent.START, track_type=TrackType.AUDIO,
            start_time_ms=0, duration_ms=segment_target_duration_ms)

        def insert_cuepoints(parts, vpabr, url, request_number):

            if request_number == 1:
                payload = protobug.dumps(CuepointList(
                    ssap_infos=[active_cuepoint, inactive_cuepoint]))
                parts.append(
                    UMPPart(
                        part_id=UMPPartId.CUEPOINT_LIST,
                        data=io.BytesIO(payload),
                        size=len(payload),
                    ),
                )
            return parts

        profile = LiveAVProfile({
            'total_segments': total_segments,
            'segment_target_duration_ms': segment_target_duration_ms,
            'dvr_segments': total_segments - 1,
            'custom_parts_function': insert_cuepoints,
        })

        sabr_stream, rh, _ = setup_sabr_stream_av(
            sabr_response_processor=profile,
            client_info=client_info,
            logger=logger,
            url=VALID_LIVE_URL,
            broadcast_segment_target_duration_sec=segment_target_duration_ms // 1000,
        )

        collect_parts(sabr_stream)

        # First request should not include cuepoint identifier
        first_request_vpabr = rh.request_history[0].vpabr
        assert len(first_request_vpabr.ssap_playback_infos) == 0

        # Second request should include both cuepoint identifiers in the sabr context
        second_request_vpabr = rh.request_history[1].vpabr
        assert len(second_request_vpabr.ssap_playback_infos) == 2
        assert isinstance(second_request_vpabr.ssap_playback_infos[0], SsapPlaybackInfo)
        assert set(cp.cuepoint_id for cp in second_request_vpabr.ssap_playback_infos) == {'active_identifier', 'inactive_identifier'}

        # The inactive cuepoint remains until its retention period elapses.
        third_request_vpabr = rh.request_history[2].vpabr
        assert set(cp.cuepoint_id for cp in third_request_vpabr.ssap_playback_infos) == {
            'active_identifier', 'inactive_identifier'}

        after_expiry_request = next(
            request.vpabr for request in rh.request_history
            if request.vpabr.client_abr_state.player_time_ms > 32_000)
        assert {cp.cuepoint_id for cp in after_expiry_request.ssap_playback_infos} == {'active_identifier'}
