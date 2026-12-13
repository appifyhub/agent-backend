from features.external_tools.external_tool import CostEstimate, ExternalTool, ToolType
from features.external_tools.external_tool_provider_library import (
    ANTHROPIC,
    COINMARKETCAP,
    GOOGLE_AI,
    INTERNAL,
    META,
    OPEN_AI,
    PERPLEXITY,
    RAPID_API,
    REPLICATE,
    TELEGRAM,
    TWELVE_DATA,
    XAI,
    X,
)

# Tools arrays are at the end of the file

###  Open AI  ###

GPT_6_LUNA = ExternalTool(
    id = "gpt-6-luna",
    name = "GPT 6 Luna",
    provider = OPEN_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = (10 + 20) / 2,
        output_1m_tokens = (50 + 75) / 2,
    ),
)

GPT_6_1_TERRA = ExternalTool(
    id = "gpt-6.1-terra",
    name = "GPT 6.1 Terra",
    provider = OPEN_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = (100 + 200) / 2,
        output_1m_tokens = (500 + 750) / 2,
    ),
)

GPT_6_2_SOL = ExternalTool(
    id = "gpt-6.2-sol",
    name = "GPT 6.2 Sol",
    provider = OPEN_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = (200 + 400) / 2,
        output_1m_tokens = (1000 + 1500) / 2,
    ),
)

GPT_6_3_ASTRA = ExternalTool(
    id = "gpt-6.3-astra",
    name = "GPT 6.3 Astra",
    provider = OPEN_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = (800 + 1600) / 2,
        output_1m_tokens = (4000 + 6000) / 2,
    ),
)

GPT_TRANSCRIBE = ExternalTool(
    id = "gpt-transcribe",
    name = "GPT Transcribe",
    provider = OPEN_AI,
    types = [ToolType.hearing],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        second_of_runtime = 0.0075,
    ),
)

TEXT_EMBEDDING_3_SMALL = ExternalTool(
    id = "text-embedding-3-small",
    name = "Text Embedding 3 Small",
    provider = OPEN_AI,
    types = [ToolType.embedding],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = 2,
        output_1m_tokens = 2,  # probably useless for embeddings
    ),
)

TEXT_EMBEDDING_3_LARGE = ExternalTool(
    id = "text-embedding-3-large",
    name = "Text Embedding 3 Large",
    provider = OPEN_AI,
    types = [ToolType.embedding],
    cost_estimate = CostEstimate(
        pricing_url = "https://developers.openai.com/api/docs/pricing",
        input_1m_tokens = 15,
        output_1m_tokens = 15,  # probably useless for embeddings
    ),
)

###  Anthropic  ###

CLAUDE_5_5_HAIKU = ExternalTool(
    id = "claude-haiku-5-5",
    name = "Claude Haiku 5.5",
    provider = ANTHROPIC,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://platform.claude.com/docs/en/about-claude/models/overview",
        input_1m_tokens = 15,
        output_1m_tokens = 55,
        search_1m_tokens = 10,  # used with vision queries
    ),
)

CLAUDE_5_5_SONNET = ExternalTool(
    id = "claude-sonnet-5-5",
    name = "Claude Sonnet 5.5",
    provider = ANTHROPIC,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://platform.claude.com/docs/en/about-claude/models/overview",
        input_1m_tokens = 200,
        output_1m_tokens = 1000,
        search_1m_tokens = 100,  # used with vision queries
    ),
)

CLAUDE_5_5_OPUS = ExternalTool(
    id = "claude-opus-5-5",
    name = "Claude Opus 5.5",
    provider = ANTHROPIC,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://platform.claude.com/docs/en/about-claude/models/overview",
        input_1m_tokens = 400,
        output_1m_tokens = 2000,
        search_1m_tokens = 200,  # used with vision queries
    ),
)

CLAUDE_5_2_FABLE = ExternalTool(
    id = "claude-fable-5-2",
    name = "Claude Fable 5.2",
    provider = ANTHROPIC,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://platform.claude.com/docs/en/models/fable-5-2/overview",
        input_1m_tokens = 800,
        output_1m_tokens = 4000,
        search_1m_tokens = 500,  # used with vision queries
    ),
)

###  Google AI  ###

GEMINI_4_HYDROGEN = ExternalTool(
    id = "gemini-4-hydrogen",
    name = "Gemini 4 Hydrogen",
    provider = GOOGLE_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-4-hydrogen",
        input_1m_tokens = 150,
        output_1m_tokens = 750,
        web_search_query = 1.4,
    ),
)

GEMINI_4_NEON = ExternalTool(
    id = "gemini-4-neon",
    name = "Gemini 4 Neon",
    provider = GOOGLE_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-4-neon",
        input_1m_tokens = 300,
        output_1m_tokens = 1500,
        web_search_query = 1.4,
    ),
)

GEMINI_4_CARBON = ExternalTool(
    id = "gemini-4-carbon",
    name = "Gemini 4 Carbon",
    provider = GOOGLE_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-4-carbon",
        input_1m_tokens = 400,
        output_1m_tokens = 2000,
        web_search_query = 1.4,
    ),
)

GEMINI_3_8_FLASH = ExternalTool(
    id = "gemini-3.8-flash",
    name = "Gemini 3.8 Flash",
    provider = GOOGLE_AI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-3.8-flash",
        input_1m_tokens = 150,
        output_1m_tokens = 750,
        web_search_query = 1.4,
    ),
)

GEMINI_3_5_FLASH_LITE = ExternalTool(
    id = "gemini-3.5-flash-lite",
    name = "Gemini 3.5 Flash Lite",
    provider = GOOGLE_AI,
    types = [ToolType.chat, ToolType.copywriting, ToolType.vision],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite",
        input_1m_tokens = 30,
        output_1m_tokens = 250,
    ),
)

NANO_BANANA_2_LITE = ExternalTool(
    id = "gemini-3.1-flash-lite-image",
    name = "Nano Banana 2 (Lite)",
    provider = GOOGLE_AI,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite-image",
        input_1m_tokens = 25,
        output_1m_tokens = 3000,
        output_image_1k = 4,
        output_image_2k = 4,
        output_image_4k = 4,
    ),
    max_input_images = 6,
)

NANO_BANANA_2_1 = ExternalTool(
    id = "gemini-nano-banana-2.1",
    name = "Nano Banana 2.1",
    provider = GOOGLE_AI,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-nano-banana-2.1",
        input_1m_tokens = 150,
        output_1m_tokens = 3000,
        output_image_1k = 4,
        output_image_2k = 6,
        output_image_4k = 12,
    ),
    max_input_images = 14,
)

NANO_BANANA_PRO = ExternalTool(
    id = "gemini-3-pro-image",
    name = "Nano Banana Pro",
    provider = GOOGLE_AI,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://aistudio.google.com/docs/pricing#gemini-3-pro-image",
        input_1m_tokens = 200,
        output_1m_tokens = 12000,
        output_image_1k = 15,
        output_image_2k = 15,
        output_image_4k = 30,
    ),
    max_input_images = 14,
)

###  xAI  ###

GROK_4_3 = ExternalTool(
    id = "grok-4.3",
    name = "Grok 4.3",
    provider = XAI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://docs.x.ai/developers/pricing",
        input_1m_tokens = (125 + 250) / 2,
        output_1m_tokens = (250 + 500) / 2,
        web_search_query = 0.5,
    ),
)

GROK_4_7 = ExternalTool(
    id = "grok-4.7",
    name = "Grok 4.7",
    provider = XAI,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.vision, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://docs.x.ai/developers/pricing",
        input_1m_tokens = (200 + 400) / 2,
        output_1m_tokens = (600 + 1200) / 2,
        web_search_query = 0.5,
    ),
)

IMAGE_GROK_IMAGINE = ExternalTool(
    id = "grok-imagine-image",
    name = "Grok Imagine Image",
    provider = XAI,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://docs.x.ai/developers/models/grok-imagine-image",
        output_image_1k = 2,
        output_image_2k = 2,
        output_image_4k = 2,
        input_image_1k = 0.2,
        input_image_2k = 0.2,
        input_image_4k = 0.2,
        input_image_8k = 0.2,
        input_image_12k = 0.2,
    ),
    max_input_images = 5,
)

IMAGE_GROK_IMAGINE_2 = ExternalTool(
    id = "grok-imagine-image-2.0",
    name = "Grok Imagine Image 2.0",
    provider = XAI,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://docs.grok.com/developers/models/grok-imagine-image-2.0",
        output_image_1k = 6,
        output_image_2k = 8,
        input_image_1k = 1,
        input_image_2k = 1,
        input_image_4k = 1,
        input_image_8k = 1,
        input_image_12k = 1,
    ),
    max_input_images = 5,
)

###  Perplexity  ###

SONAR = ExternalTool(
    id = "perplexity/sonar",
    name = "Sonar",
    provider = PERPLEXITY,
    types = [ToolType.chat, ToolType.reasoning, ToolType.copywriting, ToolType.search],
    cost_estimate = CostEstimate(
        pricing_url = "https://docs.perplexity.ai/docs/getting-started/pricing",
        input_1m_tokens = 25,
        output_1m_tokens = 250,
        web_search_query = 0.5,
        api_call = 0.1,
    ),
)

###  Replicate  ###

IMAGE_FLUX_3 = ExternalTool(
    id = "black-forest-labs/flux-3-image",
    name = "Black Forest Labs: Flux 3 Image",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/black-forest-labs/flux-3-image",
        output_image_1k = 3,
        output_image_2k = 5,
        output_image_4k = 32,
    ),
    max_input_images = 10,
)

IMAGE_GPT_IMAGE_2_6_FLARE = ExternalTool(
    id = "openai/gpt-image-2.6-flare",
    name = "OpenAI: Image 2.6 Flare",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/openai/gpt-image-2.6-flare",
        output_image_1k = 25,
        output_image_2k = 25,
        output_image_4k = 25,
    ),
    max_input_images = 10,
)

IMAGE_GPT_IMAGE_2_6_SUNBURST = ExternalTool(
    id = "openai/gpt-image-2.6-sunburst",
    name = "OpenAI: Image 2.6 Sunburst",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/openai/gpt-image-2.6-sunburst",
        output_image_1k = 50,
        output_image_2k = 50,
        output_image_4k = 50,
    ),
    max_input_images = 10,
)

IMAGE_SEEDREAM_4_5 = ExternalTool(
    id = "bytedance/seedream-4.5",
    name = "ByteDance: SeeDream 4.5",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/bytedance/seedream-4.5",
        output_image_1k = 4,
        output_image_2k = 4,
        output_image_4k = 4,
    ),
    max_input_images = 14,
)

IMAGE_SEEDREAM_5_PRO = ExternalTool(
    id = "bytedance/seedream-5-pro",
    name = "ByteDance: SeeDream 5 Pro",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/bytedance/seedream-5-pro",
        output_image_1k = 4.5,
        output_image_2k = 9,
        output_image_4k = 9,
    ),
    max_input_images = 10,
)

IMAGE_GOOGLE_NANO_BANANA_3 = ExternalTool(
    id = "google/nano-banana-3",
    name = "Google: Nano Banana 3",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/google/nano-banana-3",
        output_image_1k = 3.5,
        output_image_2k = 5.5,
        output_image_4k = 11.5,
    ),
    max_input_images = 14,
)

IMAGE_GOOGLE_NANO_BANANA_2_1 = ExternalTool(
    id = "google/nano-banana-2.1",
    name = "Google: Nano Banana 2.1",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/google/nano-banana-2.1",
        output_image_1k = 4,
        output_image_2k = 6,
        output_image_4k = 12,
    ),
    max_input_images = 14,
)

IMAGE_GOOGLE_NANO_BANANA_PRO = ExternalTool(
    id = "google/nano-banana-pro",
    name = "Google: Nano Banana Pro",
    provider = REPLICATE,
    types = [ToolType.images_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/google/nano-banana-pro",
        output_image_1k = 15,
        output_image_2k = 15,
        output_image_4k = 30,
    ),
    max_input_images = 5,
)

VIDEO_GEN_P_VIDEO = ExternalTool(
    id = "prunaai/p-video",
    name = "Pruna AI: P-Video",
    provider = REPLICATE,
    types = [ToolType.videos_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/prunaai/p-video",
        output_video_1k_second = 2,
        output_video_2k_second = 4,
        output_video_4k_second = 4,
    ),
    max_input_images = 1,
)

VIDEO_GEN_RAY_3_2 = ExternalTool(
    id = "luma/ray-3.2",
    name = "Luma: Ray 3.2",
    provider = REPLICATE,
    types = [ToolType.videos_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/luma/ray-3.2",
        output_video_1k_second = 8,
        output_video_2k_second = 30,
        output_video_4k_second = 30,
    ),
    max_input_images = 1,
)

VIDEO_GEN_SEEDANCE_2_0_FAST = ExternalTool(
    id = "bytedance/seedance-2.0-fast",
    name = "ByteDance: Seedance 2.0 Fast",
    provider = REPLICATE,
    types = [ToolType.videos_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/bytedance/seedance-2.0-fast",
        output_video_1k_second = 15,
        output_video_2k_second = 15,
        output_video_4k_second = 15,
    ),
    max_input_images = 9,
)

VIDEO_GEN_GEMINI_OMNI_1_2_FLASH = ExternalTool(
    id = "google/gemini-omni-1.2-flash",
    name = "Google: Gemini Omni 1.2 Flash",
    provider = REPLICATE,
    types = [ToolType.videos_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/google/gemini-omni-1.2-flash",
        output_video_1k_second = 10.5,
        output_video_2k_second = 15.5,
        output_video_4k_second = 31,
    ),
    max_input_images = 6,
)

VIDEO_GEN_SEEDANCE_2_5 = ExternalTool(
    id = "bytedance/seedance-2.5",
    name = "ByteDance: Seedance 2.5",
    provider = REPLICATE,
    types = [ToolType.videos_gen],
    cost_estimate = CostEstimate(
        pricing_url = "https://replicate.com/bytedance/seedance-2.5",
        output_video_1k_second = 25,
        output_video_2k_second = 25,
        output_video_4k_second = 25,
    ),
    max_input_images = 30,
)

###  API Integrations  ###

FIAT_CURRENCY_EXCHANGE = ExternalTool(
    id = "currency-converter5.p.rapidapi.com",
    name = "RapidAPI's Fiat Converter",
    provider = RAPID_API,
    types = [ToolType.api_fiat_exchange],
    cost_estimate = CostEstimate(
        api_call = 0,
    ),
)

X_READ_POST = ExternalTool(
    id = "x.api-v2-post.read",  # made-up ID, not an actual API path
    name = "Post Reader for X",
    provider = X,
    types = [ToolType.api_twitter],
    cost_estimate = CostEstimate(
        api_call = 0.5,
    ),
)

CRYPTO_CURRENCY_EXCHANGE = ExternalTool(
    id = "v1.cryptocurrency.quotes.latest",
    name = "CoinMarketCap's Crypto Converter",
    provider = COINMARKETCAP,
    types = [ToolType.api_crypto_exchange],
    cost_estimate = CostEstimate(
        api_call = 0,
    ),
)

TWELVE_DATA_STOCK_QUOTE = ExternalTool(
    id = "quote",
    name = "Twelve Data's Stock Quote",
    provider = TWELVE_DATA,
    types = [ToolType.api_stock_quote],
    cost_estimate = CostEstimate(
        api_call = 0,
    ),
)

###  Messaging Platform Integrations  ###

TELEGRAM_MESSAGE_DELIVERY = ExternalTool(
    id = "telegram-message-delivery",
    name = "Telegram message delivery",
    provider = TELEGRAM,
    types = [ToolType.message_delivery],
    cost_estimate = CostEstimate(api_call = 0),
)

###  Meta  ###

WHATSAPP_MESSAGE_DELIVERY = ExternalTool(
    id = "whatsapp-message-delivery",
    name = "WhatsApp message delivery",
    provider = META,
    types = [ToolType.message_delivery],
    cost_estimate = CostEstimate(api_call = 0),
)

###  Internal  ###

TRANSFER_TOOL = ExternalTool(
    id = "credit_transfer",
    name = "Internal Credit Transfer",
    provider = INTERNAL,
    types = [ToolType.credit_transfer],
    cost_estimate = CostEstimate(),
)

###  All External Tools  ###

ALL_EXTERNAL_TOOLS = [
    # Open AI
    GPT_6_LUNA,
    GPT_6_1_TERRA,
    GPT_6_2_SOL,
    GPT_6_3_ASTRA,
    GPT_TRANSCRIBE,
    TEXT_EMBEDDING_3_SMALL,
    TEXT_EMBEDDING_3_LARGE,
    # Anthropic
    CLAUDE_5_5_HAIKU,
    CLAUDE_5_5_SONNET,
    CLAUDE_5_5_OPUS,
    CLAUDE_5_2_FABLE,
    # Google AI
    GEMINI_3_5_FLASH_LITE,
    GEMINI_3_8_FLASH,
    GEMINI_4_HYDROGEN,
    GEMINI_4_NEON,
    GEMINI_4_CARBON,
    NANO_BANANA_2_LITE,
    NANO_BANANA_2_1,
    NANO_BANANA_PRO,
    # xAI
    GROK_4_3,
    GROK_4_7,
    IMAGE_GROK_IMAGINE,
    IMAGE_GROK_IMAGINE_2,
    # Perplexity
    SONAR,
    # Replicate
    IMAGE_FLUX_3,
    IMAGE_GPT_IMAGE_2_6_FLARE,
    IMAGE_GPT_IMAGE_2_6_SUNBURST,
    IMAGE_SEEDREAM_4_5,
    IMAGE_SEEDREAM_5_PRO,
    IMAGE_GOOGLE_NANO_BANANA_3,
    IMAGE_GOOGLE_NANO_BANANA_2_1,
    IMAGE_GOOGLE_NANO_BANANA_PRO,
    VIDEO_GEN_P_VIDEO,
    VIDEO_GEN_RAY_3_2,
    VIDEO_GEN_SEEDANCE_2_0_FAST,
    VIDEO_GEN_GEMINI_OMNI_1_2_FLASH,
    VIDEO_GEN_SEEDANCE_2_5,
    # API Integrations
    FIAT_CURRENCY_EXCHANGE,
    X_READ_POST,
    CRYPTO_CURRENCY_EXCHANGE,
    TWELVE_DATA_STOCK_QUOTE,
    #  Messaging Platform Integrations
    TELEGRAM_MESSAGE_DELIVERY,
    WHATSAPP_MESSAGE_DELIVERY,
    # Internal
    TRANSFER_TOOL,
]
