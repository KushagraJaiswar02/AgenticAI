# JARVIS tool schema baseline

These estimates use the same serialized ToolDefinition character count as Gemini metrics (one token per four characters, rounded up). Sent rows are incremental contributions to the full catalog. Excluded rows are standalone estimates and do not contribute to the total.

| Tool | Estimated schema tokens (Gemini metrics) | Group | In normal catalog |
| --- | ---: | --- | --- |
| get_page_content | 536 | browser | Yes |
| youtube_open_channel | 338 | youtube | Yes |
| youtube_play | 264 | youtube | Yes |
| youtube_video_details | 254 | youtube | Yes |
| create_file | 225 | filesystem | Yes |
| youtube_seek | 225 | system | Yes |
| search_web | 211 | browser | Yes |
| create_directory | 191 | filesystem | Yes |
| youtube_list_playlists | 179 | youtube | Yes |
| open_url | 175 | browser | Yes |
| youtube_status | 160 | system | Yes |
| youtube_pause | 155 | system | Yes |
| youtube_resume | 155 | system | Yes |
| youtube_inspect | 133 | youtube | No |
| change_directory | 122 | filesystem | Yes |
| search_files | 114 | filesystem | Yes |
| write_file | 112 | filesystem | Yes |
| youtube_search | 109 | youtube | No |
| youtube_discover | 106 | youtube | Yes |
| copy_file | 103 | filesystem | Yes |
| rename_file | 102 | filesystem | Yes |
| move_file | 100 | filesystem | Yes |
| youtube_channel_latest_video | 100 | youtube | Yes |
| youtube_perception | 99 | youtube | No |
| list_directory | 93 | filesystem | Yes |
| delete_file | 91 | filesystem | Yes |
| read_file | 89 | filesystem | Yes |
| youtube_clear_rating | 77 | youtube | No |
| youtube_dislike | 75 | youtube | No |
| calculator | 73 | system | Yes |
| open_application | 73 | system | Yes |
| open_browser | 73 | browser | Yes |
| youtube_like | 73 | youtube | No |
| weather | 71 | system | Yes |
| system_info | 64 | system | Yes |
| get_current_page | 60 | browser | Yes |
| date | 52 | system | Yes |
| time | 52 | system | Yes |
| **Total sent (32 tools)** | **4718** | | |
