from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, String, Integer, Enum, TIMESTAMP, func, ForeignKey, Text, Boolean, BigInteger, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import True_

Base = declarative_base()

class APIKey(Base):
    __tablename__ = 'api_key_management'

    key_id = Column(String(64), primary_key=True)
    api_key = Column(String(128), nullable=False)
    status = Column(Enum('ACTIVE', 'QUOTA_EXCEEDED', 'DISABLED', 'INVALID'), default='ACTIVE')
    quota_used = Column(Integer, default=0)
    quota_limit = Column(Integer, default=10000)
    last_used = Column(TIMESTAMP, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    script_type = Column(String(25))


class ChannelMaster(Base):
    __tablename__ = 'channel_master'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    channel_id = Column(String(64), unique=True)
    channel_name = Column(String(255), nullable=False)
    custom_url = Column(String(255))
    country = Column(String(100))
    published_at = Column(DateTime)
    created_at = Column(TIMESTAMP, server_default=func.now())

    videos = relationship('VideoMaster', back_populates='channel')
    stats = relationship('ChannelStats', back_populates='channel')


class ChannelStats(Base):
    __tablename__ = 'channel_stats'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    channel_id = Column(String(64), ForeignKey('channel_master.channel_id'))
    date = Column(DateTime)
    view_count = Column(BigInteger)
    subscriber_count = Column(BigInteger)
    video_count = Column(Integer)
    fetched_at = Column(TIMESTAMP, server_default=func.now())

    channel = relationship('ChannelMaster', back_populates='stats')


class VideoMaster(Base):
    __tablename__ = 'video_master'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    video_id = Column(String(64), unique=True)
    channel_id = Column(String(64), ForeignKey('channel_master.channel_id'))
    title = Column(Text)
    description = Column(Text)
    published_at = Column(DateTime)
    duration = Column(BigInteger)
    quality = Column(String(255))
    language = Column(String(100))
    tags = Column(Text)
    hash_tags = Column(Text)
    thumbnail = Column(String(255))
    is_short = Column(Boolean, default=False)
    is_vod = Column(Boolean, default=False)
    is_live = Column(Boolean, default=False)
    is_age_restricted = Column(Boolean, default=False)
    captured_at = Column(TIMESTAMP, server_default=func.now())

    channel = relationship('ChannelMaster', back_populates='videos')
    live_stats = relationship('VideoLiveStats', back_populates='video')
    stats = relationship('VideoStats', back_populates='video')
    comments = relationship('Comment', back_populates='video')
    transcripts = relationship('Transcript', back_populates='video')


class VideoLiveStats(Base):
    __tablename__ = 'video_live_stats'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    video_id = Column(String(64), ForeignKey('video_master.video_id'))
    concurrent_viewers = Column(BigInteger)
    view_count = Column(BigInteger)
    actual_start_time = Column(DateTime)
    description = Column(Text)
    captured_at = Column(TIMESTAMP, server_default=func.now())

    video = relationship('VideoMaster', back_populates='live_stats')


class VideoStats(Base):
    __tablename__ = 'video_stats'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    video_id = Column(String(64), ForeignKey('video_master.video_id'))
    view_count = Column(BigInteger)
    like_count = Column(BigInteger)
    dislike_count = Column(BigInteger)
    comment_count = Column(BigInteger)
    is_fetched = Column(Boolean, default=True)
    captured_at = Column(TIMESTAMP, server_default=func.now())

    video = relationship('VideoMaster', back_populates='stats')


class Comment(Base):
    __tablename__ = 'comment'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    comment_id = Column(String(64), unique=True)
    video_id = Column(String(64), ForeignKey('video_master.video_id'))
    author_name = Column(String(255))
    comment_text = Column(Text)
    published_at = Column(DateTime)
    like_count = Column(Integer)

    video = relationship('VideoMaster', back_populates='comments')
    threads = relationship('Thread', back_populates='comment')


class Thread(Base):
    __tablename__ = 'thread'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    thread_id = Column(String(64))
    comment_id = Column(String(64), ForeignKey('comment.comment_id'))
    author_name = Column(String(255))
    reply_text = Column(Text)
    published_at = Column(DateTime)
    like_count = Column(Integer)

    comment = relationship('Comment', back_populates='threads')


class Transcript(Base):
    __tablename__ = 'transcript'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    video_id = Column(String(64), ForeignKey('video_master.video_id'))
    transcript_text = Column(Text)
    language_code = Column(String(10))
    captured_at = Column(TIMESTAMP, server_default=func.now())

    video = relationship('VideoMaster', back_populates='transcripts')


class APILimitManagement(Base):
    __tablename__ = 'api_limit_management'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    qouta_percent = Column(Integer)
    time_limit = Column(Integer)


class ScriptFreqHandler(Base):
    __tablename__ = 'script_freq_handler'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    script_name = Column(String(128), nullable=False)
    freq = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

class ScriptStatus (Base):
    __tablename__ = 'script_status'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    instance_id = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
