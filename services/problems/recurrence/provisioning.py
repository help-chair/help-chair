"""Aprovisionamiento explícito; nunca modifica ni elimina recursos existentes."""

from nats.js.api import AckPolicy, ConsumerConfig, RetentionPolicy, StorageType, StreamConfig
from nats.js.errors import NotFoundError

from recurrence.cli import positive
from recurrence.consumer import MAX_MESSAGE, bind
from recurrence.validation import ObservationError


async def provision(js, context):
    max_bytes = positive("OBSERVATIONS_MAX_BYTES")
    max_age = positive("OBSERVATIONS_MAX_AGE_SECONDS")
    ack_wait = positive("OBSERVATIONS_ACK_WAIT_SECONDS")
    max_deliver = positive("OBSERVATIONS_MAX_DELIVER")
    if max_bytes < MAX_MESSAGE:
        raise ObservationError("invalid-stream-capacity")
    try:
        await js.stream_info(context.stream)
    except NotFoundError:
        await js.add_stream(
            config=StreamConfig(
                name=context.stream,
                subjects=[context.subject],
                storage=StorageType.FILE,
                retention=RetentionPolicy.LIMITS,
                max_msg_size=MAX_MESSAGE,
                max_bytes=max_bytes,
                max_age=max_age,
            )
        )
    # Comprueba primero el stream: un recurso ajeno no debe recibir un consumidor nuevo.
    stream = (await js.stream_info(context.stream)).config
    if (
        stream.subjects != [context.subject]
        or stream.storage != StorageType.FILE
        or stream.retention != RetentionPolicy.LIMITS
        or stream.mirror
        or stream.sources
        or stream.max_msg_size != MAX_MESSAGE
        or stream.max_bytes != max_bytes
        or stream.max_age != max_age
    ):
        raise ObservationError("incompatible-existing-stream")
    try:
        consumer = (await js.consumer_info(context.stream, context.consumer)).config
    except NotFoundError:
        consumer = (
            await js.add_consumer(
                context.stream,
                config=ConsumerConfig(
                    durable_name=context.consumer,
                    filter_subject=context.subject,
                    ack_policy=AckPolicy.EXPLICIT,
                    ack_wait=ack_wait,
                    max_deliver=max_deliver,
                    max_ack_pending=1,
                ),
            )
        ).config
    if consumer.ack_wait != ack_wait or consumer.max_deliver != max_deliver:
        raise ObservationError("incompatible-existing-consumer")
    subscription = await bind(js, context)
    await subscription.unsubscribe()
