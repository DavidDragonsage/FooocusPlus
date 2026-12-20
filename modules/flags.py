from enum import IntEnum, Enum


disabled = 'Disabled'
enabled = 'Enabled'
subtle_variation = 'Vary'
upscale_15 = 'Upscale (1.5x)'
upscale_2 = 'Upscale (2x)'
upscale_fast = 'Upscale (Fast 2x)'

# set by modules.config:
custom_performance = 15

uov_list = [disabled, subtle_variation, upscale_15, upscale_2, upscale_fast]

enhancement_uov_before = "Before First Enhancement"
enhancement_uov_after = "After Last Enhancement"
enhancement_uov_processing_order = [enhancement_uov_before, enhancement_uov_after]

enhancement_uov_prompt_type_original = 'Original Prompts'
enhancement_uov_prompt_type_last_filled = 'Last Filled Enhancement Prompts'
enhancement_uov_prompt_types = [enhancement_uov_prompt_type_original, enhancement_uov_prompt_type_last_filled]

clip_skip_max = 6

default_vae = 'Default (model)'

refiner_swap_method = 'joint'

default_input_image_tab = 'uov_tab'
input_image_tab_ids = ['uov_tab', 'ip_tab', 'inpaint_tab', 'enhance_tab']

cn_ip = "ImagePrompt"
cn_ip_face = "FaceSwap"
cn_canny = "PyraCanny"
cn_cpds = "CPDS"

ip_list = [cn_ip, cn_canny, cn_cpds, cn_ip_face]
default_ip = cn_ip

default_parameters = {
    cn_ip: (0.5, 0.6), cn_ip_face: (0.9, 0.75), cn_canny: (0.5, 1.0), cn_cpds: (0.5, 1.0)
}  # stop, weight

output_formats = ['png', 'jpeg', 'webp']

inpaint_mask_models = ['u2net', 'u2netp', 'u2net_human_seg',
    'u2net_cloth_seg', 'silueta', 'isnet-general-use',
    'isnet-anime', 'sam', 'birefnet-general']
edit_bg_mask_models = ['u2net', 'u2netp', 'u2net_human_seg',
    'silueta', 'isnet-general-use', 'isnet-anime',
    'birefnet-general']
inpaint_mask_cloth_category = ['full', 'upper', 'lower']
inpaint_mask_sam_model = ['vit_b', 'vit_l', 'vit_h']

inpaint_engine_versions = ['None', 'v2.5', 'v2.6']
inpaint_option_default = 'Inpaint Default (blend) or Outpaint (extend)'
inpaint_option_detail = 'Improve Detail (face, hand, eyes, etc.)'
inpaint_option_modify = 'Modify Content (add objects, replace background, etc.)'
inpaint_options = [inpaint_option_default, inpaint_option_detail, inpaint_option_modify]

# legacy options for backward compatibility:
legacy_inpaint_options = [
    'Inpaint or Outpaint (default)',
    'Modify Content (add objects, change background, etc.)'
]


# Define the master Free_U dictionary
FREEU_DATA = {
    "A: Automatic1111 Default":         [1.2, 1.4, 0.9, 0.2],
    "B: Realistic Portraits":           [0.9, 0.8, 0.9, 0.3],
    "C: Minimal":                       [1.1, 1.2, 0.6, 0.4],
    "D: FooocusPlus Default - Realism": [1.1, 1.15, 0.85, 0.35],
    "E: Creator's Default - Fantasy":   [1.3, 1.4, 0.9, 0.2],
    "F: Original Fooocus - Subtle":     [1.01, 1.02, 0.99, 0.95],
    "G: GreyScope Default":             [1.2, 1.0, 0.6, 0.4],
    "H: SD1.5 Default":                 [1.5, 1.6, 0.9, 0.2]
}

# Define the constant for your default choice
DEFAULT_FREEU_KEY = "D: FooocusPlus Default - Realism"


describe_type_photo = 'Photograph'
describe_type_anime = 'Art/Anime'
describe_types = [describe_type_photo, describe_type_anime]


CIVITAI_NO_KARRAS = ["euler", "euler_ancestral", "heun", "dpm_fast", "dpm_adaptive", "ddim", "uni_pc"]

# fooocus: a1111 (Civitai)
KSAMPLER = {
    "euler": "Euler",
    "euler_ancestral": "Euler a",
    "heun": "Heun",
    "heunpp2": "",
    "dpm_2": "DPM2",
    "dpm_2_ancestral": "DPM2 a",
    "lms": "LMS",
    "dpm_fast": "DPM fast",
    "dpm_adaptive": "DPM adaptive",
    "dpmpp_2s_ancestral": "DPM++ 2S a",
    "dpmpp_sde": "DPM++ SDE",
    "dpmpp_sde_gpu": "DPM++ SDE",
    "dpmpp_2m": "DPM++ 2M",
    "dpmpp_2m_sde": "DPM++ 2M SDE",
    "dpmpp_2m_sde_gpu": "DPM++ 2M SDE",
    "dpmpp_3m_sde": "",
    "dpmpp_3m_sde_gpu": "",
    "ddpm": "",
    "lcm": "LCM",
    "tcd": "TCD",
    "restart": "Restart"
}

SAMPLER_EXTRA = {
    "ddim": "DDIM",
    "uni_pc": "UniPC",
    "uni_pc_bh2": ""
}

SAMPLERS = KSAMPLER | SAMPLER_EXTRA
KSAMPLER_NAMES = list(KSAMPLER.keys())
SAMPLER_NAMES = KSAMPLER_NAMES + list(SAMPLER_EXTRA.keys())
sampler_list = sorted(SAMPLER_NAMES)

SCHEDULER_NAMES = [
    "align_your_steps",
    "ddim_uniform",
    "edm_playground_v2.5",
    "exponential",
    "lcm",
    "karras",
    "normal",
    "simple",
    "sgm_uniform",
    "tcd",
    "turbo"
]
scheduler_list = SCHEDULER_NAMES


COMFY_KSAMPLER_NAMES = [
    'ddpm',
    'deis',
    'dpm_2',
    'dpm_2_ancestral',
    'dpm_adaptive',
    'dpm_fast',
    'dpmpp_2m',
    'dpmpp_2m_sde',
    'dpmpp_2m_sde_gpu',
    'dpmpp_2s_ancestral',
    'dpmpp_3m_sde',
    'dpmpp_3m_sde_gpu',
    'dpmpp_sde',
    'dpmpp_sde_gpu',
    'euler',
    'euler_ancestral',
    'euler_ancestral_cfg_pp',
    'euler_cfg_pp',
    'heun',
    'heunpp2',
    'ipndm',
    'ipndm_v',
    'lcm',
    'lms',
    'restart',
    'tcd'
]

COMFY_SAMPLER_NAMES = COMFY_KSAMPLER_NAMES + [
    "ddim",
    "uni_pc",
    "uni_pc_bh2"
]
comfy_sampler_list = sorted(COMFY_SAMPLER_NAMES)

COMFY_SCHEDULER_NAMES = [
    'align_your_steps',
    'beta',
    'ddim_uniform',
    'exponential',
    'karras',
    'lcm',
    'normal',
    'sgm_uniform',
    'simple',
    'tcd',
    'turbo'
]
comfy_scheduler_list = COMFY_SCHEDULER_NAMES


FLUX_VAES = {
    'Standard | ae.safetensors': 'https://huggingface.co/lovis93/testllm/resolve/ed9cf1af7465cebca4649157f118e331cf2a084f/ae.safetensors?download=true',
    'FlashPhoto | flashPhotoFLUXVAE_v10.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/flashPhotoFLUXVAE_v10.safetensors',
    'Greyscale | UltraFlux_greyscale_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/UltraFlux_greyscale_vae_FP.safetensors',
    'HighRes | UltraFlux.safetensors': 'https://huggingface.co/Owen777/UltraFlux-v1/resolve/main/vae/diffusion_pytorch_model.safetensors?download=true',
    'Sepia | UltraFlux_sepia_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/UltraFlux_sepia_vae_FP.safetensors'
}

KREA_VAES = {
    'Greyscale | krea2_greyscale_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/krea2_greyscale_vae_FP.safetensors',
    'HighRes | hdrVAEAnimaKrea2QWEN_bf16.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/hdrVAEAnimaKrea2QWEN_bf16.safetensors',
    'Sepia | krea2_sepia_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/krea2_sepia_vae_FP.safetensors',
    'Standard | qwen_image_vae.safetensors': 'https://huggingface.co/Comfy-Org/Krea-2/resolve/main/vae/qwen_image_vae.safetensors'
}

SD15_VAES = {
    'Anime | kl-f8-anime2.vae.safetensors': 'https://huggingface.co/Lucetepolis/FuzzyHazel/resolve/35441d242134aa7c8a8c4224f6cdb67e88262de0/kl-f8-anime2.vae.safetensors',
    'Clear | ClearVAE_V2.3_fp16.safetensors': 'https://huggingface.co/Jonytoryzasdk/anything_kl-f8-anime2_vae-ft-mse-840000-ema-pruned_blessed_clearvae_fp16_cleaned/resolve/main/ClearVAE_V2.3_fp16.safetensors',
    'Greyscale | sd15_greyscale_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sd15_greyscale_vae_FP.safetensors',
    'SAI | vae-ft-mse-840000-ema-pruned.safetensors': 'https://huggingface.co/stabilityai/sd-vae-ft-mse-original/resolve/main/vae-ft-mse-840000-ema-pruned.safetensors',
    'Sepia | sd15_sepia_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sd15_sepia_vae_FP.safetensors'
}

SD3_VAES = {
    "Greyscale | sd3x_greyscale_vae_FP.safetensors": "https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sd3x_greyscale_vae_FP.safetensors",
    "Sepia | sd3x_sepia_vae_FP.safetensors": "https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sd3x_sepia_vae_FP.safetensors",
    "Standard | sd3x_fp16.vae.safetensors": "https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sd3x_fp16.vae.safetensors"
}

SDXL_VAES = {
    'Bright | toonEffectHyperColor_ultrabright.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/toonEffectHyperColor_ultrabright.safetensors',
    'Greyscale | sdxl_greyscale_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sdxl_greyscale_vae_FP.safetensors',
    'Natural | sdxlNaturalSkintone_bf16.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sdxlNaturalSkintone_bf16.safetensors',
    'Night | nightPhotoHDR_sdxlBASE.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/nightPhotoHDR_sdxlBASE.safetensors',
    'Sepia | sdxl_sepia_vae_FP.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/sdxl_sepia_vae_FP.safetensors',
    'Soft | softFastVAESDXLPONY_v10.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/softFastVAESDXLPONY_v10.safetensors',
    'Toon | toonEffectHyperColor_toonEffectVAE.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/toonEffectHyperColor_toonEffectVAE.safetensors',
    'Warm | hdrEffectVAE_v3BF16.safetensors': 'https://huggingface.co/DavidDragonsage/FooocusPlus/resolve/main/support/VAE/hdrEffectVAE_v3BF16.safetensors'
}


def extract_vae_filename(vae_string: str) -> str:
    # Extracts the physical filename from a curated label
    # (e.g. 'Natural | sdxl...' -> 'sdxl...')
    if not vae_string or vae_string == 'Default (model)':
        return vae_string
    return vae_string.split(' | ')[-1].strip()


# Strings to look for in Z-Image model filenames
Z_IMAGE_MODEL_KEYWORDS = ['z-image', 'z_image', 'zimage', 'z-img', 'z_img', 'zimg']
TURBO_MODEL_KEYWORDS = ['turbo']

# Strings to look for in Z-Image workflows
Z_IMAGE_METHOD_KEYWORDS = ['zit', 'zib']
TURBO_METHOD_KEYWORDS = ['zit']


backend_engines = ['Fooocus', 'Comfy', 'Kolors+', 'SD3x', 'HyDiT+', 'Flux']

model_file_filter = {
        'SD3x'   : ['sd3'],
        'Flux'   : ['flux', 'krea', 'z-image', 'z_image'],
        'HyDiT'  : ['hunyuan'],
        }
model_file_filter['Fooocus'] = model_file_filter['SD3x'] + model_file_filter['Flux'] + model_file_filter['HyDiT']


task_class_mapping = {
            'Fooocus': 'SDXL-Fooocus',
            'Comfy'  : 'SDXL-Comfy',
            'Kolors+': 'Kwai-Kolors+',
            'SD3x'   : 'SD3.5x',
            'HyDiT'  : 'Hunyuan-DiT',
            'HyDiT+' : 'Hunyuan-DiT+',
            'Flux'   : 'Flux.1',
            'SD1'    : 'SD1',
            }
def get_taskclass_by_fullname(fullname):
    # if the key is already valid, return it:
    if fullname in task_class_mapping:
        return fullname

    # Otherwise, look for the full
    # display name in the list:
    for taskclass, fname in task_class_mapping.items():
        if fname == fullname:
            return taskclass
    return None

comfy_classes = ['Comfy', 'Kolors+', 'SD3x', 'HyDiT+', 'Flux', 'SD1']

pag_eligible_classes = ['Comfy', 'Kolors+', 'SD1']
pag_excluded_keywords = ['fast', 'turbo']

default_class_params = {
    'Fooocus': {
        'disvisible': [],
        'disinteractive': [],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': sampler_list,
        'available_scheduler_name': scheduler_list,
        'backend_params': {},
        },
    'Comfy': {
        'disvisible': ["sharpness"],
        'disinteractive': [],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {},
        },
    'Kolors+': {
        'disvisible': ["backend_selection", "performance_selection", "refiner_model", "sharpness"],
        'disinteractive': ["enhance_checkbox", "base_model", "refiner_model"],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {
            "task_method": "kolors_text2image",
            "llms_model": "quant8",
            },
        },
    'SD3x': {
        'disvisible': ["backend_selection", "performance_selection", "refiner_model", "sharpness"],
        'disinteractive': ["enhance_checkbox", "refiner_model"],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {
            "task_method": "sd3x_base",
            },
        },
    'HyDiT+': {
        'disvisible': ["backend_selection", "performance_selection", "refiner_model", "sharpness"],
        'disinteractive': ["enhance_checkbox", "base_model", "scheduler_name"],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {
            "task_method": "hydit_base",
            },
        },
    'Flux': {
        'disvisible': ["backend_selection", "performance_selection", "refiner_model", "sharpness"],
        'disinteractive': ["enhance_checkbox", "refiner_model"],
        'available_aspect_ratios_selection': 'Standard',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {
            "task_method": "flux_base",
            "clip_model": "auto",
            "base_model_dtype": "auto",
            },
        },
    'SD1': {
        'disvisible': ['backend_selection', 'performance_selection', 'sharpness'],
        'disinteractive': ['enhance_checkbox', 'refiner_model'],
        'available_aspect_ratios_selection': 'SD1.5',
        'available_sampler_name': comfy_sampler_list,
        'available_scheduler_name': comfy_scheduler_list,
        'backend_params': {'task_method': 'sd15_TG'}
        },
    }

get_engine_default_params = lambda x: default_class_params['Fooocus'] if x not in default_class_params else default_class_params[x]
get_engine_default_backend_params = lambda x: get_engine_default_params(x).get('backend_params', default_class_params['Fooocus']['backend_params'])

class MetadataScheme(Enum):
    FOOOCUS = 'fooocus'
    SIMPLE = 'simple'
    A1111 = 'a1111'

metadata_scheme = [
    ('Fooocus', MetadataScheme.SIMPLE.value),
    ('A1111', MetadataScheme.A1111.value),
]

class OutputFormat(Enum):
    PNG = 'png'
    JPEG = 'jpeg'
    WEBP = 'webp'

    @classmethod
    def list(cls) -> list:
        return list(map(lambda c: c.value, cls))

class EditFormat(Enum):
    PNG = 'png'
    GIF = 'gif'
    JPEG = 'jpeg'
    WEBP = 'webp'

    @classmethod
    def list(cls) -> list:
        return list(map(lambda c: c.value, cls))

class PerformanceLoRA(Enum):
    Quality = None
    Speed = None
    Custom = None
    Extreme_Speed = 'sdxl_lcm_lora.safetensors'
    Lightning = 'sdxl_lightning_4step_lora.safetensors'
    Hyper_SD = 'sdxl_hyper_sd_4step_lora.safetensors'


class Steps(IntEnum):
    Quality = 60
    Speed = 30
    Custom = custom_performance # from modules.config
    Extreme_Speed = 8
    Lightning = 4
    Hyper_SD = 4

    @classmethod
    def keys(cls) -> list:
        return list(map(lambda c: c, Steps.__members__))


class StepsUOV(IntEnum):
    Quality = 36
    Speed = 18
    Custom = 12
    Extreme_Speed = 8
    Lightning = 4
    Hyper_SD = 4


class Performance(Enum):
    Quality = 'Quality'
    Speed = 'Speed'
    Custom = 'Custom'
    Extreme_Speed = 'Extreme Speed'
    Lightning = 'Lightning'
    Hyper_SD = 'Hyper-SD'

    @classmethod
    def list(cls) -> list:
        return list(map(lambda c: (c.name, c.value), cls))

    @classmethod
    def values(cls) -> list:
        return list(map(lambda c: c.value, cls))

    @classmethod
    def by_steps(cls, steps: int | str):
        return cls[Steps(int(steps)).name]

    @classmethod
    def has_restricted_features(cls, x) -> bool:
        if isinstance(x, Performance):
            x = x.value
        return x in [cls.Extreme_Speed.value, cls.Lightning.value, cls.Hyper_SD.value]

    def steps(self) -> int | None:
        return Steps[self.name].value if self.name in Steps.__members__ else None

    def steps_uov(self) -> int | None:
        return StepsUOV[self.name].value if self.name in StepsUOV.__members__ else None

    def lora_filename(self) -> str | None:
        return PerformanceLoRA[self.name].value if self.name in PerformanceLoRA.__members__ else None
