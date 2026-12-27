import json
import os
from dataclasses import asdict
from datetime import datetime
from typing import Optional

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode

from usescases.scheduled_messages.scheduled_message import ScheduledFile, ScheduledMessage

# Table "ScheduledMessages"
#    Message: PartitionKey "message", RowKey <id>
#    File parts: PartitionKey "files-<id>", RowKey "<file index>-<part index>", data00..data14
TABLE_NAME = 'ScheduledMessages'
MESSAGE_PARTITION = 'message'
# Azure Table limits: 64 KiB per binary property and 1 MiB per entity.
PROPERTY_SIZE = 64 * 1024
PROPERTIES_PER_PART = 15
PART_SIZE = PROPERTY_SIZE * PROPERTIES_PER_PART


class ScheduledMessagesDao:
    def __init__(self, table):
        self.table = table

    def add(self, message: ScheduledMessage, contents: list[bytes]) -> None:
        self.__create_table_if_not_exists()
        # Files first: a message is only visible once everything it needs is stored.
        try:
            for file_index, content in enumerate(contents):
                for part_index, start in enumerate(range(0, len(content), PART_SIZE)):
                    part = content[start:start + PART_SIZE]
                    entity = {'PartitionKey': f'files-{message.id}', 'RowKey': f'{file_index:02d}-{part_index:04d}'}
                    for n, offset in enumerate(range(0, len(part), PROPERTY_SIZE)):
                        entity[f'data{n:02d}'] = part[offset:offset + PROPERTY_SIZE]
                    self.table.create_entity(entity=entity)

            self.table.create_entity(entity=self.__to_entity(message))
        except Exception:
            self.__delete_files(message.id)
            raise

    def get(self, message_id: str) -> Optional[ScheduledMessage]:
        try:
            entity = self.table.get_entity(partition_key=MESSAGE_PARTITION, row_key=message_id)
        except ResourceNotFoundError:
            return None
        return self.__to_message(entity)

    def get_all(self) -> list[ScheduledMessage]:
        try:
            entities = self.table.query_entities(f"PartitionKey eq '{MESSAGE_PARTITION}'")
            return sorted((self.__to_message(e) for e in entities), key=lambda m: (m.send_at, m.id))
        except ResourceNotFoundError:
            return []  # no table yet: nothing was ever scheduled

    def get_files(self, message: ScheduledMessage) -> list[bytes]:
        parts = sorted(
            self.table.query_entities(f"PartitionKey eq 'files-{message.id}'"),
            key=lambda e: e['RowKey'])
        contents = [bytearray() for _ in message.files]
        for part in parts:
            file_index = int(part['RowKey'].split('-')[0])
            for name in sorted(k for k in part if k.startswith('data')):
                contents[file_index] += part[name]

        if [len(c) for c in contents] != [f.size for f in message.files]:
            raise ValueError(f'Stored files of scheduled message "{message.id}" are incomplete')
        return [bytes(c) for c in contents]

    def try_update(self, message: ScheduledMessage) -> bool:
        """Saves the message only if nobody changed or deleted it since it was read."""
        try:
            result = self.table.update_entity(
                entity=self.__to_entity(message),
                mode=UpdateMode.REPLACE,
                etag=message.etag,
                match_condition=MatchConditions.IfNotModified)
        except (ResourceModifiedError, ResourceNotFoundError):
            return False
        message.etag = result['etag']
        return True

    def delete(self, message_id: str) -> None:
        self.table.delete_entity(partition_key=MESSAGE_PARTITION, row_key=message_id)
        self.__delete_files(message_id)

    def try_delete(self, message: ScheduledMessage) -> bool:
        """Deletes the message only if nobody claimed or changed it since it was read."""
        try:
            self.table.delete_entity(
                partition_key=MESSAGE_PARTITION,
                row_key=message.id,
                etag=message.etag,
                match_condition=MatchConditions.IfNotModified)
        except ResourceModifiedError:
            return False
        self.__delete_files(message.id)
        return True

    def __create_table_if_not_exists(self) -> None:
        try:
            self.table.create_table()
        except ResourceExistsError:
            pass

    def __delete_files(self, message_id: str) -> None:
        parts = self.table.query_entities(f"PartitionKey eq 'files-{message_id}'", select=['PartitionKey', 'RowKey'])
        for part in list(parts):
            self.table.delete_entity(partition_key=part['PartitionKey'], row_key=part['RowKey'])

    def __to_entity(self, message: ScheduledMessage) -> dict:
        return {
            'PartitionKey': MESSAGE_PARTITION,
            'RowKey': message.id,
            'send_at': message.send_at.isoformat(),
            # Discord ids do not fit the 32 bit integer the client assumes
            'guild_id': str(message.guild_id),
            'channel_id': str(message.channel_id),
            'author_id': str(message.author_id),
            'author_name': message.author_name,
            'content': message.content,
            'files': json.dumps([asdict(f) for f in message.files]),
            'status': message.status,
            'claimed_at': message.claimed_at.isoformat() if message.claimed_at else ''
        }

    def __to_message(self, entity) -> ScheduledMessage:
        return ScheduledMessage(
            id=entity['RowKey'],
            send_at=datetime.fromisoformat(entity['send_at']),
            guild_id=int(entity['guild_id']),
            channel_id=int(entity['channel_id']),
            author_id=int(entity['author_id']),
            author_name=entity['author_name'],
            content=entity.get('content', ''),
            files=[ScheduledFile(**f) for f in json.loads(entity['files'])],
            status=entity['status'],
            claimed_at=datetime.fromisoformat(entity['claimed_at']) if entity.get('claimed_at') else None,
            etag=entity.metadata['etag'])


_dao: Optional[ScheduledMessagesDao] = None


def get_scheduled_messages_dao() -> ScheduledMessagesDao:
    """Connects on first use, so the bot still starts when the storage is unavailable."""
    global _dao
    if _dao is None:
        connection = TableServiceClient.from_connection_string(os.environ.get('AZURE_STORAGE_CONNECTION_STRING'))
        _dao = ScheduledMessagesDao(connection.get_table_client(TABLE_NAME))
    return _dao
