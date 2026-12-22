import copy
import numpy as np
import re
import threading

import args_manager
import common
import modules.config as config
import modules.flags as flags
import modules.loader as loader
import modules.util as util
from modules.ar_util import AR_split
from enhanced.translator import interpret, \
    interpret_warn, render
from extras.inpaint_mask import generate_mask_from_image, SAMOptions

from modules.meta_parser import \
    get_metadata_parser, parse_log_text_to_dict, \
    read_meta_from_image

from modules.patch import PatchSettings, patch_settings, patch_all
from pathlib import Path


patch_all()
_image_type = 'Text-to-Image'


def build_image_type(async_task, base_type, update_global=True):
    # creates and refines the Image Type
    # metadata string using parameters
    # from the AsyncTask __init__ function

    global _image_type
    final_type = base_type

    if base_type == 'Comfy Upscale':
        factor = getattr(async_task, 'comfy_upscale_factor', 2.0)
        if getattr(async_task, 'comfy_fast_upscale', False):
            final_type = f'Comfy Fast Upscale ({factor}x)'
        else:
            denoise = getattr(async_task, 'comfy_upscale_denoise', 0.25)
            final_type = f'Comfy Ultimate SD Upscale ({factor}x, Denoise: {denoise})'

    elif base_type == 'Comfy PAG':
        strength = getattr(async_task, 'pag_strength', 3.0)
        denoise = getattr(async_task, 'pag_denoise', 0.60)
        final_type = f'Comfy PAG (Strength: {strength}, Denoise: {denoise})'

    # Refine IC-Light
    elif base_type == 'IC-Light':
        source = getattr(async_task, 'iclight_source_radio', [])
        if source:
            final_type = f'IC-Light ({source})'

    # Refine UOV
    elif base_type == 'Upscale or Variation':
        raw_method = getattr(async_task, 'uov_method', [])
        method = re.sub(r"[()]", "", raw_method)
        if method == 'Disabled':
            final_type = 'Text-to-Image'
        elif method == 'Vary':
            vary_strength = getattr(async_task, 'overwrite_vary_strength', [])
            final_type = f'Variation (Strength: {vary_strength})'
        else:
            upscale_strength = getattr(async_task, 'overwrite_upscale_strength', [])
            final_type = f'{method} (Strength: {upscale_strength})'

    # Refine Image Prompt
    elif base_type == 'Image Prompt':
        active_slots = getattr(async_task, 'active_ip_slots', [])
        if active_slots:
            # Format using the exact 1-based
            # physical slot index captured at initialization
            numbered_types = [f'{slot_num}. {cn_type}' for slot_num, cn_type in active_slots]
            final_type = f"Image Prompt ({', '.join(numbered_types)})"

    # Refine Outpainting
    elif base_type == 'Outpainting':
        selections = getattr(async_task, 'outpaint_selections', [])
        if selections:
            extensions_list = []

            # Map each active direction sequentially (Left -> Right -> Top -> Bottom)
            for direction in ['Left', 'Right', 'Top', 'Bottom']:
                if direction in selections:
                    if direction == 'Left':
                        multiplier = getattr(async_task, 'outpaint_left_multiplier', 0.3)
                    elif direction == 'Right':
                        multiplier = getattr(async_task, 'outpaint_right_multiplier', 0.3)
                    elif direction == 'Top':
                        multiplier = getattr(async_task, 'outpaint_top_multiplier', 0.3)
                    elif direction == 'Bottom':
                        multiplier = getattr(async_task, 'outpaint_bottom_multiplier', 0.3)

                    # Round to exactly one decimal place
                    pct = round(multiplier * 100, 1)

                    # If it is a whole number (e.g. 50.0),
                    # cast to int to drop the .0
                    if pct.is_integer():
                        pct = int(pct)

                    extensions_list.append(f"{direction} {pct}%")

            # Formats exactly to:
            # "Outpainting, Extensions: Top 40.5%, Bottom 50%", etc.
            final_type = f"Outpainting, Extensions: {', '.join(extensions_list)}"

    # Refine Inpainting
    elif base_type == 'Inpainting':
        engine = getattr(async_task, 'inpaint_engine', [])
        inpaint_method = getattr(async_task, 'inpaint_mode', 'Inpaint Default: Blend')
        final_type = f'{inpaint_method} (Engine: {engine})'

    # Append Auto-Upscale details if enabled and
    # not already present (Non-Duplication Guard)
    if base_type != 'Comfy Upscale' and getattr(async_task, 'is_comfy_auto_upscale', False):
        factor = getattr(async_task, 'comfy_upscale_factor', 2.0)
        if getattr(async_task, 'comfy_fast_upscale', False):
            tag = f'with Fast Auto-Upscale ({factor}x)'
        else:
            denoise = getattr(async_task, 'comfy_upscale_denoise', 0.25)
            tag = f'with Auto-Upscale ({factor}x, Denoise: {denoise})'

        if tag not in final_type:
            final_type = f'{final_type} {tag}'

    # Append Auto-PAG details if enabled and
    # not already present (Non-Duplication Guard)
    if getattr(async_task, 'is_auto_pag', False):
        strength = getattr(async_task, 'pag_strength', 3.0)
        if getattr(async_task, 'is_comfy_upscale', False):
            pag_denoise = getattr(async_task, 'pag_denoise', 0.60)
        else:
            pag_denoise = 1.0
        pag_tag = f'with Auto-PAG (Strength: {strength}, Denoise: {pag_denoise})'
        if pag_tag not in final_type:
            final_type = f'{final_type} {pag_tag}'

    # Append FreeU details if enabled and
    # not already present (Non-Duplication Guard)
    if getattr(async_task, 'freeu_enabled', False):
        if 'with FreeU' not in final_type:
            preset = getattr(async_task, 'freeu_preset_name', flags.DEFAULT_FREEU_KEY)
            is_modified = getattr(async_task, 'freeu_modified', False)
            mod_suffix = ", Modified" if is_modified else ""
            final_type = f"{final_type} with FreeU ({preset}{mod_suffix})"

    # Append Seamless Tiling if enabled and
    # not already present (Non-Duplication Guard)
    if getattr(async_task, 'seamless_tiling', False):
        if 'Seamless Tiling' not in final_type:
            final_type = f"{final_type} / Seamless Tiling"

    # Only modify the global variable if explicitly requested
    if update_global:
        _image_type = final_type

    return final_type


class AsyncTask:
    def __init__(self, args):
        from modules.flags import Performance, MetadataScheme, ip_list, disabled, task_class_mapping
        from modules.util import get_enabled_loras, is_valid_image
        from modules.config import default_max_lora_number
        from enhanced.backend import comfyd

        global _image_type
        normalize_lines = lambda text: re.sub(r'[\r\n]+', ' ', text)

        self.args = args.copy()
        self.yields = []
        self.results = []
        self.image_times = []
        self.last_stop = False
        self.processing = False

        self.performance_loras = []

        if len(args) == 0:
            return

#        print()
#        print(f"Args Stack Length: {len(args)}")
#        print()
#        print(f'Args List: {args}')

        args.reverse()
        self.generate_image_grid = config.default_generate_image_grid
        common.last_grid_path = ''
        self.prompt = normalize_lines(config.default_prompt)
        self.negative_prompt = config.default_prompt_negative

        self.style_selections = args.pop()
        self.v2_substyle = getattr(
            config, 'v2_substyle', 'Default')

        try:
            self.performance_selection = Performance(common.performance_selection)
        except:
            self.performance_selection = Performance.Speed

        self.steps = self.performance_selection.steps()
        self.original_steps = self.steps

        self.aspect_ratios_selection = common.resolution
        self.image_quantity = config.default_image_quantity
        self.output_format = config.default_output_format
        self.seed = int(common.saved_seed)
        self.read_wildcards_in_order = common.read_wildcards_in_order
        self.sharpness = config.default_sample_sharpness
        self.cfg_scale = config.default_cfg_scale
        self.base_model_name = loader.base_model_name
        self.refiner_model_name = config.default_refiner
        self.refiner_switch = config.default_refiner_switch

        self.loras = get_enabled_loras(config.lora_data)

        self.input_image_checkbox = config.default_input_image_checkbox
        is_comfy_mode = bool(common.default_engine) or getattr(config, 'default_comfy_sdxl_checkbox', False)
        if self.input_image_checkbox:
            # if in Comfy mode:
            if is_comfy_mode:
                self.current_tab = getattr(common, 'comfy_input_tab_name', 'comfy_upscale')
            else:
                self.current_tab = common.current_tab_name
        else:
            self.current_tab = ''

        self.uov_method = config.default_uov_method
        self.uov_input_image = common.uov_image_buffer.copy() if common.uov_image_buffer is not None else None

        self.outpaint_selections = getattr(common,
            'outpaint_selections', [])
        self.outpaint_extension = getattr(common,
            'outpaint_extension', False)

        if self.outpaint_extension:
            # Safely convert percentage (30-100) to decimal multiplier (0.3 - 1.0)
            self.outpaint_left_multiplier = (getattr(common, 'outpaint_left_percent', 100.0) / 100.0) if 'Left' in self.outpaint_selections else 0.3
            self.outpaint_right_multiplier = (getattr(common, 'outpaint_right_percent', 100.0) / 100.0) if 'Right' in self.outpaint_selections else 0.3
            self.outpaint_top_multiplier = (getattr(common, 'outpaint_top_percent', 100.0) / 100.0) if 'Top' in self.outpaint_selections else 0.3
            self.outpaint_bottom_multiplier = (getattr(common, 'outpaint_bottom_percent', 100.0) / 100.0) if 'Bottom' in self.outpaint_selections else 0.3
        else:
            # Standard 30% Outpaint extension:
            self.outpaint_left_multiplier = 0.3
            self.outpaint_right_multiplier = 0.3
            self.outpaint_top_multiplier = 0.3
            self.outpaint_bottom_multiplier = 0.3

        self.inpaint_input_image = common.inpaint_image_buffer.copy() if common.inpaint_image_buffer is not None else None
        self.inpaint_additional_prompt = getattr(common,
            'inpaint_additional_prompt', '')
        self.inpaint_mask_image_upload = common.inpaint_mask_buffer.copy() if common.inpaint_mask_buffer is not None else None

        if self.current_tab == 'inpaint' and not self.outpaint_selections:
            interpret(f'[Worker] Inpaint Image Status:', util.is_valid_image(self.inpaint_input_image))
            mask_status = util.is_valid_image(self.inpaint_mask_image_upload)
            interpret(f'[Worker] Inpaint Mask Status:', mask_status)
            if not mask_status and common.is_auto_masking:
                interpret_warn('Inpaint Auto-Masking failed!')
                interpret('Please try restarting', 'FooocusPlus')
                interpret('but also make a bug report at GitHub or the Pure Fooocus Facebook group.')

        self.disable_preview = common.disable_preview
        self.disable_seed_increment = common.disable_seed_increment
        self.black_out_nsfw = common.black_out_nsfw

        self.adm_scaler_positive = common.adm_scaler_positive
        self.adm_scaler_negative = common.adm_scaler_negative
        self.adm_scaler_end = common.adm_scaler_end
        self.adaptive_cfg = config.default_cfg_tsnr

        self.clip_skip = config.default_clip_skip

        self.sampler_name = config.default_sampler
        self.scheduler_name = config.default_scheduler
        self.vae_name = common.current_vae
        self.vae_sharpness = getattr(common, 'vae_sharpness', 0.0)
        self.luminance = getattr(common, 'luminance', 0)

        self.overwrite_step = config.default_overwrite_step
        self.overwrite_switch = config.default_overwrite_switch
        self.overwrite_width = common.overwrite_width
        self.overwrite_height = common.overwrite_height
        self.overwrite_vary_strength = common.vary_strength

        self.overwrite_upscale_strength = config.default_overwrite_upscale
        self.mixing_image_prompt_and_vary_upscale = common.mixing_ip_uov
        self.mixing_image_prompt_and_inpaint = common.mixing_ip_inpaint

        self.debugging_cn_preprocessor = common.debugging_cn_preprocessor
        self.skipping_cn_preprocessor = common.skipping_cn_preprocessor
        self.canny_low_threshold = common.canny_low_threshold
        self.canny_high_threshold = common.canny_high_threshold
        self.refiner_swap_method = common.refiner_swap_method
        self.controlnet_softness = common.controlnet_softness

        self.freeu_enabled, self.freeu_b1, self.freeu_b2, self.freeu_s1, self.freeu_s2 = common.freeu_settings
        self.freeu_preset_name = getattr(common, 'freeu_preset_name', flags.DEFAULT_FREEU_KEY)
        self.freeu_modified = getattr(common, 'freeu_modified', False)

        self.debugging_inpaint_preprocessor = common.debugging_inpaint_preprocessor
        self.inpaint_disable_initial_latent = common.inpaint_disable_initial_latent
        self.inpaint_engine = common.inpaint_engine
        self.inpaint_strength = common.inpaint_strength
        self.inpaint_respective_field = common.inpaint_respective_field

        self.inpaint_advanced_masking_checkbox = config.default_inpaint_advanced_masking_checkbox
        self.invert_mask_checkbox = config.default_invert_mask_checkbox
        self.inpaint_erode_or_dilate = common.inpaint_erode_or_dilate

        self.params_backend = args.pop().copy()
        self.backfill_prompt = self.params_backend.pop('backfill_prompt')
        self.translation_methods = self.params_backend.pop('translation_methods')
        self.comfyd_active_checkbox = self.params_backend.pop('comfyd_active_checkbox')

        self.save_final_enhanced_image_only = config.default_save_only_final_enhanced_image

        if args_manager.args.disable_metadata:
            self.save_metadata_to_images = False
            self.metadata_scheme = MetadataScheme('simple')
        else:
            self.save_metadata_to_images = config.default_save_metadata_to_images

            # Use the specific logic for the scheme
            scheme_name = getattr(config, 'default_metadata_scheme', 'simple')
            if scheme_name != 'a1111':
                scheme_name = 'simple'
            self.metadata_scheme = MetadataScheme(scheme_name)

        all_ip_images_are_none = all(slot['image'] is None for slot in config.ip_slots)

        if self.mixing_image_prompt_and_vary_upscale:
            if all_ip_images_are_none:
                interpret_warn('[Worker] Mix Image Prompt & Upscale/Variation is enabled but all the Image Prompt slots are empty!')
            else:
                interpret('Upscale or Variation is operating in "Mix Image Prompt & Vary/Upscale" mode')

        if self.mixing_image_prompt_and_inpaint:
            if all_ip_images_are_none:
                interpret_warn('[Worker] Mix Image Prompt & Inpaint is enabled but all the Image Prompt slots are empty!')
            else:
                interpret('Inpaint is operating in "Mix Image Prompt and Inpaint" mode')

        self.cn_tasks = {x: [] for x in ip_list}
        self.active_ip_slots = [] # Capture (slot_number, cn_type)

        for slot_idx, slot in enumerate(config.ip_slots):
            cn_img = slot['image']
            cn_stop = slot['stop']
            cn_weight = slot['weight']
            cn_type = slot['type']

            if cn_img is not None:
                # Use .copy() to ensure the worker
                # owns a private instance of the image data
                try:
                    # Works for both NumPy arrays and PIL Images
                    safe_img = cn_img.copy()
                except AttributeError:
                    # Fallback if it's a different object type
                    safe_img = copy.deepcopy(cn_img)

                self.cn_tasks[cn_type].append([safe_img, cn_stop, cn_weight])

                # Append the 1-based physical slot index and its type
                self.active_ip_slots.append((slot_idx + 1, cn_type))

        self.debugging_dino = common.debugging_dino
        self.dino_erode_or_dilate = common.dino_erode_or_dilate
        self.debugging_enhance_masks_checkbox =     common.debugging_enhance_masks

        self.enhance_input_image = common.enhance_image_buffer.copy() if common.enhance_image_buffer is not None else None
        self.enhance_checkbox = config.default_enhance_checkbox
        self.enhance_uov_method = config.default_enhance_uov_method
        self.enhance_uov_processing_order = config.default_enhance_uov_processing_order
        self.enhance_uov_prompt_type = config.default_enhance_uov_prompt_type
        self.enhance_ctrls = []
        for _ in range(config.default_enhance_tabs):
            enhance_enabled = args.pop()
            enhance_mask_dino_prompt_text = args.pop()
            enhance_prompt = args.pop()
            enhance_negative_prompt = args.pop()
            enhance_mask_model = args.pop()
            enhance_mask_cloth_category = args.pop()
            enhance_mask_sam_model = args.pop()
            enhance_mask_text_threshold = args.pop()
            enhance_mask_box_threshold = args.pop()
            enhance_mask_sam_max_detections = args.pop()
            enhance_inpaint_disable_initial_latent = args.pop()
            enhance_inpaint_engine = args.pop()
            enhance_inpaint_strength = args.pop()
            enhance_inpaint_respective_field = args.pop()
            enhance_inpaint_erode_or_dilate = args.pop()
            enhance_mask_invert = args.pop()
            if enhance_enabled:
                self.enhance_ctrls.append([
                    enhance_mask_dino_prompt_text,
                    enhance_prompt,
                    enhance_negative_prompt,
                    enhance_mask_model,
                    enhance_mask_cloth_category,
                    enhance_mask_sam_model,
                    enhance_mask_text_threshold,
                    enhance_mask_box_threshold,
                    enhance_mask_sam_max_detections,
                    enhance_inpaint_disable_initial_latent,
                    enhance_inpaint_engine,
                    enhance_inpaint_strength,
                    enhance_inpaint_respective_field,
                    enhance_inpaint_erode_or_dilate,
                    enhance_mask_invert
                ])
        self.should_enhance = self.enhance_checkbox and (self.enhance_uov_method != disabled.casefold() or len(self.enhance_ctrls) > 0)
        self.images_to_enhance_count = 0
        self.enhance_stats = {}

        # print(f'params_backend:{self.params_backend}')

        # Use SDXL in Fooocus mode or Comfy mode
        self.task_class = self.params_backend.pop('backend_engine', 'Fooocus')
        self.task_name = self.params_backend.pop('preset', 'Default')
        self.task_method = self.params_backend.pop('task_method', 'text2image')
        if common.default_engine:
            self.task_class = common.default_engine.get('backend_engine')
            self.task_method = common.default_engine.get('backend_params', {}).get('task_method')
        elif getattr(config, 'default_comfy_sdxl_checkbox', False):
            # Route SDXL presets into Comfy mode
            interpret('Generating SDXL compatible models in Comfy mode')
            self.task_class = 'Comfy'
            model_name_lower = str(self.base_model_name).lower()
            if '.gguf' in model_name_lower:
                if 'pony' in model_name_lower:
                    self.task_method = 'sdxl_pony_gguf'
                else:
                    self.task_method = 'sdxl_base_gguf'
            else:
                self.task_method = 'sdxl_base'

        #print(f'task_class={self.task_class}, task_name={self.task_name}, task_method={self.task_method}')

        self.layer_method = 'Blend the Foreground with IC-Light'
        self.layer_input_image = common.layer_image_buffer.copy() if common.layer_image_buffer is not None else None

        self.iclight_enable = common.features_tab_name == 'layer' and common.features_checkbox and is_valid_image(common.layer_image_buffer)
        if self.iclight_enable:
            interpret('[Worker] IC-Light enabled')
        self.iclight_source_radio = common.iclight_source_radio

        if self.iclight_enable:
            self.task_class = 'Comfy'
            self.task_name = 'default'
            self.task_method = self.layer_method


        # Comfy Upscale Image buffer capture
        self.comfy_upscale_image = common.comfy_upscale_image_buffer.copy() if common.comfy_upscale_image_buffer is not None else None
        self.comfy_upscale_factor = getattr(common, 'comfy_upscale_factor', 2.0)
        self.comfy_upscale_denoise = getattr(common, 'comfy_upscale_denoise', 0.25)

        self.comfy_auto_upscale = getattr(common, 'comfy_auto_upscale', False)
        self.comfy_fast_upscale = getattr(common, 'comfy_fast_upscale', False)

        # Route task engine if Comfy Upscale is selected
        self.is_comfy_upscale = (
            common.comfy_active and
            self.input_image_checkbox and
            self.current_tab == 'comfy_upscale' and
            self.comfy_upscale_image is not None and
            not self.comfy_auto_upscale
        )

        self.is_comfy_auto_upscale = (
            common.comfy_active and
            self.comfy_auto_upscale and
            not self.is_comfy_upscale
        )

        if self.is_comfy_upscale:
            self.iclight_enable = False

            # Calculate and store clean dimensional reporting
            if self.comfy_upscale_image is not None and isinstance(self.comfy_upscale_image, np.ndarray):
                self.orig_h, self.orig_w = self.comfy_upscale_image.shape[:2]
                target_w = int(self.orig_w * self.comfy_upscale_factor)
                target_h = int(self.orig_h * self.comfy_upscale_factor)

                # Leverage native Fooocus override mechanism
                self.overwrite_width = target_w
                self.overwrite_height = target_h
                self.aspect_ratios_selection = f'{target_w}×{target_h}'

                interpret('[Worker] Input Image size:', f'{self.orig_w}×{self.orig_h}')
                interpret('[Worker] Upscale target size:', f'{target_w}×{target_h} ({self.comfy_upscale_factor}x)')
            else:
                self.orig_w, self.orig_h = 0, 0

        if self.is_comfy_auto_upscale:
            # Calculate target upscale dimensions for
            # standard text2image generation
            base_w, base_h = AR_split(self.aspect_ratios_selection)
            self.orig_w, self.orig_h = int(base_w), int(base_h)
            self.upscale_target_w = int(self.orig_w * self.comfy_upscale_factor)
            self.upscale_target_h = int(self.orig_h * self.comfy_upscale_factor)

            interpret('[Worker] Generated Image size:', f'{self.orig_w}×{self.orig_h}')
            interpret('[Worker] Auto-Upscale target size:', f'{self.upscale_target_w}×{self.upscale_target_h} ({self.comfy_upscale_factor}x)')


        # PAG Image buffer & settings capture
        self.pag_image = common.pag_image_buffer.copy() if common.pag_image_buffer is not None else None
        self.auto_pag = getattr(common, 'auto_pag', False)
        method_lower = str(self.task_method or '').lower()
        if method_lower.startswith('sd15') or method_lower.startswith('kolors'):
            self.pag_strength = getattr(common, 'pag_SD1_strength', 2.0)
        else:
            self.pag_strength = getattr(common, 'pag_SDXL_strength', 3.0)
        self.pag_denoise = getattr(common, 'pag_denoise', 0.60)

        # Auto-exclude non-UNet families
        # (Flux/Z-Image/Krea2, SD3x, HyDiT+,
        # Fooocus, IC-Light)
        pag_eligible_classes = flags.pag_eligible_classes
        preset_lower = str(getattr(args_manager.args, 'preset', self.task_name)).lower()
        task_name_lower = str(self.task_name or '').lower()

        if self.overwrite_step > 0:
            effective_steps = self.overwrite_step
        else:
            effective_steps = self.steps

        has_excluded_keyword = False
        for kw in flags.pag_excluded_keywords:
            if kw in preset_lower or kw in task_name_lower or kw in method_lower:
                has_excluded_keyword = True
                break

        is_distilled_mode = (
            has_excluded_keyword or
            (self.task_class == 'Comfy' and Performance.has_restricted_features(self.performance_selection.value)) or
            (effective_steps is not None and 0 < effective_steps <= 8)
        )

        self.is_pag_compatible = (
            (self.task_class in pag_eligible_classes) and
            not self.iclight_enable and
            not is_distilled_mode
        )

        self.is_comfy_pag = (
            common.comfy_active and
            self.input_image_checkbox and
            self.current_tab == 'comfy_pag' and
            self.pag_image is not None and
            not self.auto_pag and
            self.is_pag_compatible
        )

        if self.is_comfy_pag:
            self.iclight_enable = False
            if isinstance(self.pag_image, np.ndarray):
                self.orig_h, self.orig_w = self.pag_image.shape[:2]
                self.overwrite_width = self.orig_w
                self.overwrite_height = self.orig_h
                self.aspect_ratios_selection = f'{self.orig_w}×{self.orig_h}'
                interpret('[Worker] PAG Input Image size:', f'{self.orig_w}×{self.orig_h}')
                interpret('[Worker] PAG Strength / Denoise:', f'{self.pag_strength} / {self.pag_denoise}')
            else:
                self.orig_w, self.orig_h = 0, 0
        elif self.pag_image is not None and self.current_tab == 'comfy_pag':
            interpret(
                '[Worker] PAG Canvas inactive:',
                f'comfy_active={common.comfy_active}, input_chk={self.input_image_checkbox}, '
                f'tab={self.current_tab}, auto_pag={self.auto_pag}, '
                f'task_class={self.task_class}, pag_compat={self.is_pag_compatible}'
            )


        is_fast_canvas_upscale = getattr(self, 'is_comfy_upscale', False) and getattr(self, 'comfy_fast_upscale', False)

        self.is_auto_pag = (
            common.comfy_active and
            self.auto_pag and
            not self.is_comfy_pag and
            not is_fast_canvas_upscale and
            self.is_pag_compatible
        )

        if self.is_auto_pag:
            if getattr(self, 'is_comfy_upscale', False):
                auto_pag_denoise = self.pag_denoise
            else:
                auto_pag_denoise = 1.0
            interpret('[Worker] Auto-PAG Strength / Denoise:', f'{self.pag_strength} / {auto_pag_denoise}')

        if common.comfy_active and self.auto_pag and self.task_class in flags.comfy_classes and not self.is_pag_compatible:
            if is_distilled_mode:
                interpret('[Worker] Auto-PAG auto-excluded for Fast/Turbo or <=8-step preset:', args_manager.args.preset)
            else:
                interpret('[Worker] Auto-PAG auto-excluded for model family:', self.task_class)

        # Update full class name AFTER
        # any potential task_class override
        self.task_class_full = task_class_mapping[self.task_class]

        if self.task_class in ['Kolors+', 'Flux', 'HyDiT+', 'SD3x'] and self.task_name not in ['Kolors+', 'Flux', 'HyDiT+', 'SD3x']:
            self.task_name = self.task_class
        # Map up to 6 active user LoRAs
        # sequentially for all Comfy-class backends
        if self.task_class in flags.comfy_classes:
            for i in range(min(len(self.loras), 6)):
                slot_num = i + 1
                self.params_backend.update({
                    f"lora_{slot_num}": self.loras[i][0],
                    f"lora_{slot_num}_strength": self.loras[i][1]
                })
        ui_options = {
            'iclight_enable': self.iclight_enable,
            'iclight_source_radio': self.iclight_source_radio,
            }
        if self.task_name == 'default' and self.task_class == 'Comfy' and self.iclight_enable:
            self.params_backend.update({"ui_options": ui_options})

        self.inpaint_mode = getattr(common, 'inpaint_mode', 'Inpaint Modify/Replace')

        self.seamless_tiling = getattr(common, 'seamless_tiling', False)

        # Determine the initial base Image Type
        # based on frozen parameters
        if getattr(self, 'is_comfy_upscale', False):
            base_type = 'Comfy Upscale'
        elif getattr(self, 'is_comfy_pag', False):
            base_type = 'Comfy PAG'
        elif self.iclight_enable:
            base_type = 'IC-Light'
        elif self.current_tab == 'uov' and self.uov_input_image is not None:
            base_type = "Upscale or Variation"
        elif self.current_tab == 'ip' and any(self.cn_tasks.values()):
            base_type = 'Image Prompt'
        elif self.current_tab == 'inpaint' and self.inpaint_input_image is not None:
            if self.outpaint_selections:
                base_type = 'Outpainting'
            else:
                base_type = "Inpainting"
        elif self.should_enhance:
            base_type = 'Enhance'
        else:
            base_type = 'Text-to-Image'

        # Initialize/Reset the global _image_type for this task
        build_image_type(self, base_type, update_global=True)

async_tasks = []


class EarlyReturnException(BaseException):
    pass


def worker():
    global async_tasks

    import os
    import traceback
    import math
    import torch
    import time
    import random
    import cv2
    import modules.default_pipeline as pipeline
    import modules.core as core
    import modules.patch
    import ldm_patched.modules.model_management as model_management
    import extras.preprocessors as preprocessors
    import modules.inpaint_worker as inpaint_worker
    import modules.constants as constants
    import extras.ip_adapter as ip_adapter
    import extras.face_crop
    import enhanced.version as version

    from datetime import datetime

    from enhanced.backend import comfyd, comfyclient_pipeline as comfypipeline
    from backend_base.comfy_task import get_comfy_task, default_kolors_base_model_name
    from extras.censor import default_censor
    from extras.expansion import safe_str
    from modules.flags import Performance
    from modules.private_logger import log
    from modules.sdxl_styles import apply_style, get_random_style, fooocus_expansion, apply_arrays, random_style_name
    from modules.upscaler import perform_upscale, execute_fast_upscale
    from modules.util import (remove_empty_str,
        HWC3, resize_image,
        get_image_shape_ceil, set_image_shape_ceil,
        get_shape_ceil, resample_image, erode_or_dilate,
        parse_lora_references_from_prompt, apply_wildcards)

    pid = os.getpid()
    print()
    interpret('Starting the FooocusPlus generative AI worker...')

    try:
        async_gradio_app = common.GRADIO_ROOT
    except Exception as e:
        print(e)
    model_management.print_memory_info()


    def progressbar(async_task, number, arg_text):
        text = interpret(arg_text, '', True)
        interpret('[Worker]', text)
        async_task.yields.append(['preview', (number, text, None)])
        return

    def yield_result(async_task, imgs, progressbar_index, black_out_nsfw, censor=True, do_not_show_finished_images=False):
        if not isinstance(imgs, list):
            imgs = [imgs]

        if censor and (config.default_black_out_nsfw or black_out_nsfw):
            progressbar(async_task, progressbar_index, 'Checking for NSFW content...')
            imgs = default_censor(imgs)

        async_task.results = async_task.results + imgs

        if do_not_show_finished_images:
            return

        async_task.yields.append(['results', async_task.results])
        return


    def build_clean_positive_parts(task, use_expansion):
        base_pos_parts = []
        for item in task['positive']:
            if isinstance(item, str) and item.strip():
                base_pos_parts.append(item)
            else:
                continue

        expansion_text = task.get('expansion', '')
        task_prompt_text = task.get('task_prompt', '').strip()

        if use_expansion and expansion_text and base_pos_parts and base_pos_parts[-1] == expansion_text:
            pos_parts = base_pos_parts[:-1]
            clean_expansion = expansion_text.strip()
            if task_prompt_text and clean_expansion.startswith(task_prompt_text):
                clean_expansion = clean_expansion[len(task_prompt_text):].lstrip(' ,')
            elif task_prompt_text:
                stripped_prompt = task_prompt_text.rstrip(' ,.')
                if stripped_prompt and clean_expansion.startswith(stripped_prompt):
                    clean_expansion = clean_expansion[len(stripped_prompt):].lstrip(' ,.')
            if clean_expansion:
                pos_parts.append(clean_expansion)
            return pos_parts
        else:
            return base_pos_parts


    def process_task(all_steps,
        async_task, callback, controlnet_canny_path, controlnet_cpds_path, current_task_id,
        denoising_strength, final_scheduler_name, goals, initial_latent, steps, switch, positive_cond,
        negative_cond, task, loras, tiled, use_expansion, width, height, base_progress, preparation_steps,
        total_count, show_intermediate_results, persist_image=True):
        task_start_time = time.perf_counter()

        # Introduce Fooocus V2 support to Comfy:
        # combine the styled prompt and
        # the prompt expansion cleanly without duplicating task_prompt
        combined_positive = ', '.join(build_clean_positive_parts(task, use_expansion))

        base_neg_parts = []
        for item in task['negative']:
            if isinstance(item, str) and item.strip():
                base_neg_parts.append(item)
            else:
                continue
        combined_negative = ', '.join(base_neg_parts)

        if async_task.last_stop is not False:
            model_management.interrupt_current_processing()

        if async_task.task_class in flags.comfy_classes:
            # --- FAST CANVAS UPSCALE (Bypasses Comfy, completes in ~1.5s) ---
            if getattr(async_task, 'is_comfy_upscale', False) and getattr(async_task, 'comfy_fast_upscale', False):

                progressbar(async_task, 30, 'Running Comfy Fast Upscale...')
                fast_img = execute_fast_upscale(async_task.comfy_upscale_image, async_task.comfy_upscale_factor)
                imgs = [fast_img]
                height, width = fast_img.shape[:2]

                current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * steps)
                img_paths, grid_metadata = save_and_log(
                    async_task, height,
                    imgs, task,
                    use_expansion, width,
                    loras, persist_image,
                    elapsed_time=(time.perf_counter() - task_start_time)
                    )
                yield_result(async_task, img_paths, current_progress, async_task.black_out_nsfw, False,
                    do_not_show_finished_images=not show_intermediate_results)
                return imgs, img_paths, current_progress
            # -------------------------------------

            is_canvas_upscale = getattr(async_task, 'is_comfy_upscale', False)
            is_auto_upscale = getattr(async_task, 'is_comfy_auto_upscale', False) and not getattr(async_task, 'comfy_fast_upscale', False)
            is_canvas_pag = getattr(async_task, 'is_comfy_pag', False)
            is_auto_pag = getattr(async_task, 'is_auto_pag', False)

            if is_canvas_upscale:
                task_denoise = async_task.comfy_upscale_denoise
            elif is_canvas_pag:
                task_denoise = async_task.pag_denoise
            else:
                task_denoise = denoising_strength

            # Standard parameters
            # for all generations
            default_params = dict(
                prompt=combined_positive,
                negative_prompt=combined_negative,
                width=width,
                height=height,
                base_model=async_task.base_model_name,
                sampler=async_task.sampler_name,
                scheduler=final_scheduler_name,
                cfg_scale=async_task.cfg_scale,
                steps=steps,
                denoise=task_denoise,
                workflow_name=async_task.task_method,
                seed=task['task_seed'],
                vae_name=getattr(async_task, 'vae_name', None),
                vae_sharpness=getattr(async_task, 'vae_sharpness', 0.0),
                luminance=getattr(async_task, 'luminance', 0.0)
            )
            # Only append upscale parameters if a
            # diffusion upscale is occurring
            if is_canvas_upscale or is_auto_upscale:
                default_params.update({
                    'upscale_denoise': getattr(async_task, 'comfy_upscale_denoise', 0.25),
                    'upscale_by': getattr(async_task, 'comfy_upscale_factor', 2.0),
                    'is_comfy_upscale': is_canvas_upscale,
                    'is_auto_upscale': is_auto_upscale
                })

            if is_canvas_pag or is_auto_pag:
                if is_canvas_pag or is_canvas_upscale:
                    effective_pag_denoise = getattr(async_task, 'pag_denoise', 0.60)
                else:
                    effective_pag_denoise = 1.0
                default_params.update({
                    'pag_scale': getattr(async_task, 'pag_strength', 3.0),
                    'pag_denoise': effective_pag_denoise,
                    'is_comfy_pag': is_canvas_pag,
                    'is_auto_pag': is_auto_pag
                })

            default_params.update(async_task.params_backend)
            # Route input image: check comfy_upscale_image, then pag_image, then layer_input_image (IC-Light)
            if getattr(async_task, 'is_comfy_upscale', False) and async_task.comfy_upscale_image is not None:
                input_images = [HWC3(async_task.comfy_upscale_image)]
            elif getattr(async_task, 'is_comfy_pag', False) and async_task.pag_image is not None:
                input_images = [HWC3(async_task.pag_image)]
            elif async_task.layer_input_image is not None:
                input_images = [HWC3(async_task.layer_input_image)]
            else:
                input_images = None

            try:
                options = async_task.params_backend.get('ui_options', {})
                comfy_task = get_comfy_task(async_task.task_name, async_task.task_method,
                        default_params, input_images, options)
                # Safety Net: Ensure comfy_task
                # never drops the upload payload
                if comfy_task.images is None and input_images is not None and len(input_images) > 0:
                    comfy_task.images = {'input_image': input_images[0]}

                imgs = comfypipeline.process_flow(comfy_task.name, comfy_task.params, comfy_task.images, callback=callback)

                # Apply Fast Auto-Upscale to generated images
                if getattr(async_task, 'is_comfy_auto_upscale', False) and getattr(async_task, 'comfy_fast_upscale', False):
                    current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * steps)
                    progressbar(async_task, current_progress, 'Applying Fast Auto-Upscale...')
                    imgs = [execute_fast_upscale(x, async_task.comfy_upscale_factor) for x in imgs]

                # Thread-safe metadata sync:
                # Read the task's private params
                actual_vae = comfy_task.params.params.get('vae_name')
                if actual_vae and actual_vae != 'Default (model)':
                    async_task.vae_name = actual_vae
            except ValueError as e:
                interpret('Task Error:', 'Comfy')
                interpret(str(e))
                empty_path = [np.zeros((width, height), dtype=np.uint8)]
                imgs = empty_path
                current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * steps)
                yield_result(async_task, empty_path, current_progress, async_task.black_out_nsfw, False,
                    do_not_show_finished_images=not show_intermediate_results)
                return imgs, [], current_progress

        else:

            if pipeline.model_base is not None:
                # Resolve the active inner model
                active_model = getattr(pipeline.model_base,
                    'inner_model', pipeline.model_base)
                use_tiling = getattr(async_task,
                    'seamless_tiling', False)
                util.apply_native_tiling(active_model,
                    enable=use_tiling)

            if 'cn' in goals:
                for cn_flag, cn_path in [
                    (flags.cn_canny, controlnet_canny_path),
                    (flags.cn_cpds, controlnet_cpds_path)]:
                    for cn_img, cn_stop, cn_weight in async_task.cn_tasks[cn_flag]:
                        positive_cond, negative_cond = core.apply_controlnet(
                            positive_cond, negative_cond,
                            pipeline.loaded_ControlNets[cn_path], cn_img, cn_weight, 0, cn_stop)
            imgs = pipeline.process_diffusion(
                positive_cond=positive_cond,
                negative_cond=negative_cond,
                steps=steps,
                switch=switch,
                width=width,
                height=height,
                image_seed=task['task_seed'],
                callback=callback,
                sampler_name=async_task.sampler_name,
                scheduler_name=final_scheduler_name,
                latent=initial_latent,
                denoise=denoising_strength,
                tiled=tiled,
                cfg_scale=async_task.cfg_scale,
                refiner_swap_method=async_task.refiner_swap_method,
                disable_preview=async_task.disable_preview,
                vae_sharpness=async_task.vae_sharpness,
                luminance=async_task.luminance
            )
            # Thread-safe metadata sync:
            # Read directly from the loaded model in VRAM
            if pipeline.model_base.vae_filename is not None:
                async_task.vae_name = Path(pipeline.model_base.vae_filename).name

            del positive_cond, negative_cond  # Save memory
            if inpaint_worker.current_task is not None:
                imgs = [inpaint_worker.current_task.post_process(x) for x in imgs]

        current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * steps)
        if config.default_black_out_nsfw or async_task.black_out_nsfw:
            progressbar(async_task, current_progress, 'Checking for NSFW content...')
            imgs = default_censor(imgs)
        progressbar(async_task, current_progress, interpret(f'Saving image {current_task_id + 1}/{total_count} to system...', '', True))

        img_paths, grid_metadata = save_and_log(
            async_task, height,
            imgs, task,
            use_expansion, width,
            loras, persist_image,
            elapsed_time=(time.perf_counter() - task_start_time)
            )
        yield_result(async_task, img_paths, current_progress, async_task.black_out_nsfw, False,
            do_not_show_finished_images=not show_intermediate_results)
        return imgs, img_paths, current_progress


    def apply_patch_settings(async_task):
        patch_settings[pid] = PatchSettings(
            async_task.sharpness,
            async_task.adm_scaler_end,
            async_task.adm_scaler_positive,
            async_task.adm_scaler_negative,
            async_task.controlnet_softness,
            async_task.adaptive_cfg
        )


    def build_image_grid(async_task):
        results = []

        image_count = len(async_task.results)
        if image_count < 2:
            return
        elif image_count > 16:
            image_count = 16
        elif image_count == 11 or image_count == 13:
            image_count -= 1

        for img in async_task.results:
            if isinstance(img, str) and os.path.exists(img):
                img = cv2.imread(img)
                img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            if not isinstance(img, np.ndarray):
                return
            if img.ndim != 3:
                return
            results.append(img)

        H, W, C = results[0].shape
        aspect_ratio = W/H

        for img in results:
            Hn, Wn, Cn = img.shape
            if H != Hn:
                return
            if W != Wn:
                return
            if C != Cn:
                return

        # stack landscapes and avoid partial rows:
        # image_count == 2, 3, 5 or 7
        if (image_count == 2 or (image_count % 2 != 0 and image_count <= 7)) and aspect_ratio > 1:
            cols = 1
        # align odd numbers of portraits & squares in a row:
        # image_count == 2, 3, 5 or 7
        elif image_count == 2 or (image_count % 2 != 0 and image_count <= 7):
            cols = image_count
        # image_count == 9, 12 or 15, landscape:
        elif image_count % 3 == 0 and image_count >= 9 and aspect_ratio > 1:
            cols = 3
        # image_count == 9, 12 or 15, portrait or square:
        elif image_count % 3 == 0 and image_count >= 9:
            cols = image_count // 3
        # image_count is 4, 6, 8, 10 or 14, landscape:
        elif image_count % 2 == 0 and image_count < 16 and aspect_ratio > 1:
            cols = 2
        # image_count is 4, 6, 8, 10 or 14, portrait or square:
        elif image_count % 2 == 0 and image_count < 16:
            cols = image_count // 2
        # image_count == 16
        else:
            cols = 4
        # calculate the number of rows needed for a grid
        # originally it produced a final partial row if necessary:
        rows = float(image_count) / float(cols)
        rows = int(math.ceil(rows))

        grid = np.zeros(shape=(H * rows, W * cols, C), dtype=np.uint8)

        for y in range(rows):
            for x in range(cols):
                if y * cols + x < image_count:
                    img = results[y * cols + x]
                    grid[y * H:y * H + H, x * W:x * W + W, :] = img

        try:
            # 1. Retrieve stashed items directly from the object reference
            grid_meta = getattr(async_task, 'grid_metadata_template', None)
            grid_parser = getattr(async_task, 'grid_parser', None)
            grid_task_data = getattr(async_task, 'grid_task_snapshot', None)

            if grid_parser is None or grid_task_data is None:
                grid_task_data = getattr(async_task, 'task', {})
                interpret('[Worker] Warning: Using live task data for grid (snapshot missing)')

            if grid_meta:
                valid_times = [
                    t for t in getattr(async_task, 'image_times', [])
                    if isinstance(t, (int, float)) and t >= 0
                ]
                if valid_times:
                    avg_speed = sum(valid_times) / len(valid_times)
                    grid_speed_str = f'{avg_speed:.2f} seconds/image'
                else:
                    grid_speed_str = ''

                common.last_speed = grid_speed_str
                grid_meta = [item for item in grid_meta if item[1] != 'speed']
                updated_grid_meta = []
                for item in grid_meta:
                    updated_grid_meta.append(item)
                    if item[1] == 'image_type':
                        updated_grid_meta.append(('Speed', 'speed', grid_speed_str))
                grid_meta = updated_grid_meta

            # 2. Use the logger
            grid_path_str = log(
                grid,
                grid_meta,
                grid_parser,
                async_task.output_format,
                grid_task_data,
                True
            )
            grid_path = Path(grid_path_str)
            if not grid_path.is_absolute():
                grid_path = Path(config.path_outputs) / grid_path
            common.last_grid_path = str(grid_path)

            # 3. Update results
            async_task.results = async_task.results + [grid_path_str]

            # 4. Set a "Success" flag and store the path for the UI
            async_task.grid_success = True
            async_task.grid_final_path = grid_path_str

        except Exception as e:
            interpret(f'[Worker] Failed to save the Image Grid as a file:', e)
            # Set a "Failure" flag
            async_task.grid_success = False
            async_task.results = async_task.results + [grid]

        return


    def save_and_log(async_task, height, imgs, task, use_expansion, width, loras, persist_image=True, elapsed_time=None) -> list:
        global _image_type
        img_paths = []

        # Determine the clean base type and
        # build the correct individual image type.
        # We pass update_global=False here
        # to prevent contaminating the global variable.
        base_type = _image_type.split(" with FreeU")[0] if _image_type else "Text-to-Image"
        individual_image_type = build_image_type(
            async_task, base_type, update_global=False)

        clean_positive = build_clean_positive_parts(task, use_expansion)
        log_task = task.copy()
        log_task['positive'] = clean_positive

        if elapsed_time is not None:
            per_image_time = elapsed_time / max(len(imgs), 1)
            if hasattr(async_task, 'image_times'):
                async_task.image_times.append(per_image_time)
            speed_str = f'{per_image_time:.2f} seconds/image'
            common.last_speed = speed_str
        else:
            speed_str = ''
            common.last_speed = ''

        for x in imgs:
            d = [('Prompt', 'prompt', task['log_positive_prompt']),
                 ('Negative Prompt', 'negative_prompt', task['log_negative_prompt']),
                 ('Fooocus V2 Expansion', 'prompt_expansion', task['expansion']),
                 ('Styles', 'styles',
                  str(task['styles'] if not use_expansion else [fooocus_expansion] + task['styles']))]

            # Conditionally insert Substyle directly below Styles
            if use_expansion:
                d.append(('Substyle', 'v2_substyle', async_task.v2_substyle))

            # Determine native generative resolution
            # vs upscaled delivery resolution
            is_upscaled = (
                    getattr(async_task, 'is_comfy_upscale', False) or
                    getattr(async_task, 'is_comfy_auto_upscale', False))

            base_w = getattr(async_task, 'orig_w', width)
            base_h = getattr(async_task, 'orig_h', height)

            # 1. 'Resolution' preserves the native
            # generative dimensions for reproduction
            d.extend([
                ('Performance', 'performance', async_task.performance_selection.value),
                ('Steps', 'steps', async_task.steps),
                ('Resolution', 'resolution', str((base_w, base_h)))
            ])

            # 2. 'Upscaled to' documents the true
            # pixel footprint on disk
            if is_upscaled and len(imgs) > 0 and isinstance(imgs[0], np.ndarray):
                actual_h, actual_w = imgs[0].shape[:2]
                d.append(('Upscaled to', 'upscaled_to', str((actual_w, actual_h))))

            # Extend with the rest of standard parameters
            d.extend([
                ('Seed', 'seed', str(task['task_seed'])),
                ('Base Model', 'base_model', async_task.base_model_name)
            ])

            if async_task.task_class == 'Fooocus':
                d.append(('Refiner Model', 'refiner_model', async_task.refiner_model_name))
                d.append(('Refiner Switch', 'refiner_switch', async_task.refiner_switch))

            if async_task.refiner_model_name != 'None' and async_task.task_class != 'Fooocus':
                if async_task.overwrite_switch > 0:
                    d.append(('Overwrite Switch', 'overwrite_switch', async_task.overwrite_switch))
                if async_task.refiner_swap_method != flags.refiner_swap_method:
                    d.append(('Refiner Swap Method', 'refiner_swap_method', async_task.refiner_swap_method))

            for li, (n, w) in enumerate(loras):
                if n != 'None' and async_task.task_class in ['Fooocus', 'HyDit+', 'Kolors+', 'Flux']:
                    d.append((f'LoRA {li + 1}', f'lora_combined_{li + 1}', f'{n} : {w}'))

            if async_task.freeu_enabled:
                d.append(('FreeU', 'freeu',
                        str((async_task.freeu_b1, async_task.freeu_b2, async_task.freeu_s1, async_task.freeu_s2))))

            d.append(('Guidance Scale', 'guidance_scale', async_task.cfg_scale))
            if async_task.task_class == 'Fooocus':
                d.append(('Sampling Sharpness', 'sharpness', async_task.sharpness))

            d.append(('Sampler', 'sampler', async_task.sampler_name))
            d.append(('Scheduler', 'scheduler', async_task.scheduler_name))
            d.append(('VAE', 'vae', async_task.vae_name))
            d.append(('VAE Sharpness', 'vae_sharpness', async_task.vae_sharpness))
            d.append(('Luminance', 'luminance', async_task.luminance))

            d.append(('CLIP Skip', 'clip_skip', async_task.clip_skip))

            if modules.patch.patch_settings[pid].adaptive_cfg != config.default_cfg_tsnr:
                d.append(
                    ('CFG Mimicking from TSNR', 'adaptive_cfg', modules.patch.patch_settings[pid].adaptive_cfg))

            metadata_parser = None
            if async_task.save_metadata_to_images:
                styles_name = task['styles'] if not use_expansion else [fooocus_expansion] + task['styles']
                styles_definition = {k: modules.sdxl_styles.styles[k] for k in styles_name if k and k not in ['Fooocus V2', 'Fooocus Enhance', 'Fooocus Sharp', 'Fooocus Masterpiece', 'Fooocus Photograph', 'Fooocus Negative', 'Fooocus Cinematic']}
                metadata_parser = get_metadata_parser(async_task.metadata_scheme)
                metadata_parser.set_data(task['log_positive_prompt'],
                    clean_positive,
                    task['log_negative_prompt'], task['negative'],
                    async_task.steps, async_task.base_model_name, async_task.refiner_model_name,
                    loras, async_task.vae_name, '')

            d.append(('ADM Guidance', 'adm_guidance', str((
                modules.patch.patch_settings[pid].positive_adm_scale,
                modules.patch.patch_settings[pid].negative_adm_scale,
                modules.patch.patch_settings[pid].adm_scaler_end
            ))))

            d.append(('Backend Engine', 'backend_engine', async_task.task_class_full))
            if async_task.metadata_scheme.value.lower() == 'a1111':
                metadata_temp = 'A1111'
            else:
                metadata_temp = 'Fooocus'
            d.append(('Metadata Scheme', 'metadata_scheme',
                      metadata_temp if async_task.save_metadata_to_images else async_task.save_metadata_to_images))
            d.append(('Preset', 'current_preset', args_manager.args.preset))
            d.append(('Workflow', 'task_method', async_task.task_method))

            # Inject the built Image Type directly
            # into this individual image's metadata list (d)
            d.append(('Image Type', 'image_type', individual_image_type))

            d.append(('Speed', 'speed', speed_str))

            fooocusplus_ver, hotfix, hotfix_title = version.get_fooocusplus_ver()
            d.append(('Version', 'version', f'{fooocusplus_ver}.{hotfix_title}'))


            # Save the first image metadata in the
            # batch for image grid.
            try:
                if getattr(async_task, 'grid_metadata_template', None) is None and async_task.image_quantity > 1:

                    # Dynamically build the grid image type
                    # (e.g., "Image Grid" or "Image Grid with FreeU...")

                    grid_image_type = build_image_type(
                        async_task, 'Image Grid', update_global=False)

                    # Create the stashed metadata replacing
                    # the individual type with the grid type
                    grid_d = [item for item in d if item[1] != 'image_type']
                    grid_d.append(('Image Type', 'image_type', grid_image_type))

                    async_task.grid_metadata_template = grid_d
                    async_task.grid_task_snapshot = log_task.copy()
                    async_task.grid_parser = metadata_parser

            except Exception as grid_err:
                interpret(f"\n[Worker] Global stash failed: {grid_err}\n")

            # This line must follow the metadata
            # block to save every image
            img_paths.append(log(x, d, metadata_parser, async_task.output_format, log_task, persist_image))
        # We return the first_metadata we just stashed
        # (or None if not a grid)
        return img_paths, getattr(async_task, 'grid_metadata_template', None)


    def apply_control_nets(async_task, height, ip_adapter_face_path, ip_adapter_path, width, current_progress):
        for task in async_task.cn_tasks[flags.cn_canny]:
            cn_img, cn_stop, cn_weight = task
            cn_img = resize_image(HWC3(cn_img), width=width, height=height)

            if not async_task.skipping_cn_preprocessor:
                cn_img = preprocessors.canny_pyramid(
                    cn_img, async_task.canny_low_threshold,
                    async_task.canny_high_threshold)

            cn_img = HWC3(cn_img)
            task[0] = core.numpy_to_pytorch(cn_img)
            if async_task.debugging_cn_preprocessor:
                yield_result(async_task, cn_img,
                    current_progress, async_task.black_out_nsfw,
                    do_not_show_finished_images=True)
        for task in async_task.cn_tasks[flags.cn_cpds]:
            cn_img, cn_stop, cn_weight = task
            cn_img = resize_image(HWC3(cn_img), width=width, height=height)

            if not async_task.skipping_cn_preprocessor:
                cn_img = preprocessors.cpds(cn_img)

            cn_img = HWC3(cn_img)
            task[0] = core.numpy_to_pytorch(cn_img)
            if async_task.debugging_cn_preprocessor:
                yield_result(async_task, cn_img, current_progress, async_task.black_out_nsfw, do_not_show_finished_images=True)
        for task in async_task.cn_tasks[flags.cn_ip]:
            cn_img, cn_stop, cn_weight = task
            cn_img = HWC3(cn_img)

            # https://github.com/tencent-ailab/IP-Adapter/blob/d580c50a291566bbf9fc7ac0f760506607297e6d/README.md?plain=1#L75
            cn_img = resize_image(cn_img, width=224, height=224, resize_mode=0)

            task[0] = ip_adapter.preprocess(cn_img, ip_adapter_path=ip_adapter_path)
            if async_task.debugging_cn_preprocessor:
                yield_result(async_task, cn_img, current_progress, async_task.black_out_nsfw, do_not_show_finished_images=True)
        for task in async_task.cn_tasks[flags.cn_ip_face]:
            cn_img, cn_stop, cn_weight = task
            cn_img = HWC3(cn_img)

            if not async_task.skipping_cn_preprocessor:
                cn_img = extras.face_crop.crop_image(cn_img)

            # https://github.com/tencent-ailab/IP-Adapter/blob/d580c50a291566bbf9fc7ac0f760506607297e6d/README.md?plain=1#L75
            cn_img = resize_image(cn_img, width=224, height=224, resize_mode=0)

            task[0] = ip_adapter.preprocess(cn_img, ip_adapter_path=ip_adapter_face_path)
            if async_task.debugging_cn_preprocessor:
                yield_result(async_task, cn_img, current_progress, async_task.black_out_nsfw, do_not_show_finished_images=True)
        all_ip_tasks = async_task.cn_tasks[flags.cn_ip] + async_task.cn_tasks[flags.cn_ip_face]
        if len(all_ip_tasks) > 0:
            pipeline.final_unet = ip_adapter.patch_model(pipeline.final_unet, all_ip_tasks)


    def apply_vary(async_task, uov_method, denoising_strength, uov_input_image, switch, current_progress, advance_progress=False):
        denoising_strength = async_task.overwrite_vary_strength
        shape_ceil = get_image_shape_ceil(uov_input_image)
        if shape_ceil < 1024:
            interpret('The image was resized because it was too small')
            shape_ceil = 1024
        elif shape_ceil > 2048:
            interpret('The image was resized because it was too big')
            shape_ceil = 2048
        uov_input_image = set_image_shape_ceil(uov_input_image, shape_ceil)
        initial_pixels = core.numpy_to_pytorch(uov_input_image)
        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, 'VAE encoding...')
        candidate_vae, _ = pipeline.get_candidate_vae(
            steps=async_task.steps,
            switch=switch,
            denoise=denoising_strength,
            refiner_swap_method=async_task.refiner_swap_method
        )
        initial_latent = core.encode_vae(vae=candidate_vae, pixels=initial_pixels)
        B, C, H, W = initial_latent['samples'].shape
        width = W * 8
        height = H * 8
        interpret('The final resolution is', str((width, height)))
        return uov_input_image, denoising_strength, initial_latent, width, height, current_progress


    def apply_inpaint(async_task, initial_latent, inpaint_head_model_path, inpaint_image,
            inpaint_mask, inpaint_parameterized, denoising_strength, inpaint_respective_field, switch,
            inpaint_disable_initial_latent, current_progress, skip_apply_outpaint=False,
            advance_progress=False):

        if not skip_apply_outpaint:
            inpaint_image, inpaint_mask = apply_outpaint(async_task, inpaint_image, inpaint_mask)

        inpaint_worker.current_task = inpaint_worker.InpaintWorker(
            image=inpaint_image,
            mask=inpaint_mask,
            use_fill=denoising_strength > 0.99,
            k=inpaint_respective_field
        )
        if async_task.debugging_inpaint_preprocessor:
            interpret('Debugging the inpaint preprocessor:', debugging_inpaint_preprocessor)
            yield_result(async_task, inpaint_worker.current_task.visualize_mask_processing(), 100,
                         async_task.black_out_nsfw, do_not_show_finished_images=True)
            raise EarlyReturnException

        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, 'VAE Inpaint encoding...')
        inpaint_pixel_fill = core.numpy_to_pytorch(inpaint_worker.current_task.interested_fill)
        inpaint_pixel_image = core.numpy_to_pytorch(inpaint_worker.current_task.interested_image)
        inpaint_pixel_mask = core.numpy_to_pytorch(inpaint_worker.current_task.interested_mask)
        candidate_vae, candidate_vae_swap = pipeline.get_candidate_vae(
            steps=async_task.steps,
            switch=switch,
            denoise=denoising_strength,
            refiner_swap_method=async_task.refiner_swap_method
        )
        latent_inpaint, latent_mask = core.encode_vae_inpaint(
            mask=inpaint_pixel_mask,
            vae=candidate_vae,
            pixels=inpaint_pixel_image)
        latent_swap = None
        if candidate_vae_swap is not None:
            if advance_progress:
                current_progress += 1
            progressbar(async_task, current_progress, 'VAE SD15 encoding...')
            latent_swap = core.encode_vae(
                vae=candidate_vae_swap,
                pixels=inpaint_pixel_fill)['samples']
        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, 'VAE encoding...')
        latent_fill = core.encode_vae(
            vae=candidate_vae,
            pixels=inpaint_pixel_fill)['samples']
        inpaint_worker.current_task.load_latent(
            latent_fill=latent_fill, latent_mask=latent_mask, latent_swap=latent_swap)
        if inpaint_parameterized:
            pipeline.final_unet = inpaint_worker.current_task.patch(
                inpaint_head_model_path=inpaint_head_model_path,
                inpaint_latent=latent_inpaint,
                inpaint_latent_mask=latent_mask,
                model=pipeline.final_unet
            )
        if not inpaint_disable_initial_latent:
            initial_latent = {'samples': latent_fill}
        B, C, H, W = latent_fill.shape
        height, width = H * 8, W * 8
        final_height, final_width = inpaint_worker.current_task.image.shape[:2]
        interpret(f'Final resolution is {str((final_width, final_height))}, latent is {str((width, height))}.')

        return denoising_strength, initial_latent, width, height, current_progress


    def apply_outpaint(async_task, inpaint_image, inpaint_mask):

        len_select = len(async_task.outpaint_selections)

        if len_select > 0:

            H, W, C = inpaint_image.shape
            if 'top' in async_task.outpaint_selections:
                inpaint_image = np.pad(inpaint_image,
                    [[int(H * async_task.outpaint_top_multiplier), 0],
                    [0, 0], [0, 0]], mode='edge')

                inpaint_mask = np.pad(inpaint_mask,
                    [[int(H * async_task.outpaint_top_multiplier), 0],
                    [0, 0]], mode='constant', constant_values=255)

            if 'bottom' in async_task.outpaint_selections:
                inpaint_image = np.pad(inpaint_image,
                    [[0, int(H * async_task.outpaint_bottom_multiplier)],
                     [0, 0], [0, 0]], mode='edge')

                inpaint_mask = np.pad(inpaint_mask,
                    [[0, int(H * async_task.outpaint_bottom_multiplier)],
                     [0, 0]], mode='constant', constant_values=255)

            H, W, C = inpaint_image.shape
            if 'left' in async_task.outpaint_selections:
                inpaint_image = np.pad(inpaint_image,
                    [[0, 0], [int(W * async_task.outpaint_left_multiplier), 0],
                    [0, 0]], mode='edge')

                inpaint_mask = np.pad(inpaint_mask,
                    [[0, 0], [int(W * async_task.outpaint_left_multiplier), 0]],
                    mode='constant', constant_values=255)

            if 'right' in async_task.outpaint_selections:
                inpaint_image = np.pad(inpaint_image, [[0, 0],
                    [0, int(W * async_task.outpaint_right_multiplier)],
                    [0, 0]], mode='edge')

                inpaint_mask = np.pad(inpaint_mask, [[0, 0],
                    [0, int(W * async_task.outpaint_right_multiplier)]],
                    mode='constant',  constant_values=255)

            inpaint_image = np.ascontiguousarray(inpaint_image.copy())
            inpaint_mask = np.ascontiguousarray(inpaint_mask.copy())
            async_task.inpaint_strength = 1.0
            async_task.inpaint_respective_field = 1.0

        return inpaint_image, inpaint_mask


    def apply_upscale(async_task, uov_input_image, uov_method, switch, current_progress, advance_progress=False):
        H, W, C = uov_input_image.shape
        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, f'Upscaling image from {str((W, H))}...')
        uov_input_image = perform_upscale(uov_input_image)
        interpret('Image upscaled')
        if '1.5x' in uov_method:
            f = 1.5
        elif '2x' in uov_method:
            f = 2.0
        else:
            f = 1.0
        shape_ceil = get_shape_ceil(H * f, W * f)
        if shape_ceil < 1024:
            interpret('Image is resized because it was too small')
            uov_input_image = set_image_shape_ceil(uov_input_image, 1024)
            shape_ceil = 1024
        else:
            uov_input_image = resample_image(uov_input_image, width=W * f, height=H * f)
        image_is_super_large = shape_ceil > 2800
        if 'fast' in uov_method:
            direct_return = True
        elif image_is_super_large:
            interpret('Image is too large. "Upscale (Fast 2x)" returned the very large image. '
                  'Usually "Upscale (Fast 2x)" returns very large images at 4K resolution '
                  'yields better results than SDXL image generation.')
            direct_return = True
        else:
            direct_return = False
        if direct_return:
            return direct_return, uov_input_image, None, None, None, None, None, current_progress

        tiled = True
        denoising_strength = async_task.overwrite_upscale_strength
        initial_pixels = core.numpy_to_pytorch(uov_input_image)
        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, 'VAE encoding...')
        candidate_vae, _ = pipeline.get_candidate_vae(
            steps=async_task.steps,
            switch=switch,
            denoise=denoising_strength,
            refiner_swap_method=async_task.refiner_swap_method
        )
        initial_latent = core.encode_vae(
            vae=candidate_vae,
            pixels=initial_pixels, tiled=True)
        B, C, H, W = initial_latent['samples'].shape
        width = W * 8
        height = H * 8
        interpret('The final resolution is:', str((width, height)))
        return direct_return, uov_input_image, denoising_strength, initial_latent, tiled, width, height, current_progress

    def apply_overrides(async_task, steps, height, width):
        if async_task.overwrite_step > 0:
            steps = async_task.overwrite_step
        switch = int(round(async_task.steps * async_task.refiner_switch))
        if async_task.overwrite_switch > 0:
            switch = async_task.overwrite_switch
        if async_task.overwrite_width > 0:
            width = async_task.overwrite_width
        if async_task.overwrite_height > 0:
            height = async_task.overwrite_height
        return steps, switch, width, height


    def process_prompt(async_task, prompt, negative_prompt, base_model_additional_loras, image_quantity,
                       disable_seed_increment, use_expansion, use_style, use_synthetic_refiner,
                       current_progress, advance_progress=False):
        prompts = remove_empty_str([safe_str(p) for p in prompt.splitlines()], default='')
        negative_prompts = remove_empty_str([safe_str(p) for p in negative_prompt.splitlines()], default='')
        prompt = prompts[0]
        # disable Fooocus V2 expansion when the prompt
        # is empty and Image Prompt is in use
        if (prompt == '') and (async_task.current_tab == 'ip') and async_task.input_image_checkbox:
            use_expansion = False

        extra_positive_prompts = prompts[1:] if len(prompts) > 1 else []
        extra_negative_prompts = negative_prompts[1:] if len(negative_prompts) > 1 else []

        lora_filenames = modules.util.remove_performance_lora(loader.lora_filenames,
            async_task.performance_selection)
        loras, prompt = parse_lora_references_from_prompt(prompt,
            async_task.loras, config.default_max_lora_number,
            lora_filenames=lora_filenames)
        loras += async_task.performance_loras
        if async_task.task_class in ['Fooocus']:
            if advance_progress:
                current_progress += 1
            progressbar(async_task, current_progress, 'Loading models...')
            pipeline.refresh_everything(refiner_model_name=async_task.refiner_model_name,
                base_model_name=async_task.base_model_name,
                loras=loras, base_model_additional_loras=base_model_additional_loras,
                use_synthetic_refiner=use_synthetic_refiner, vae_name=async_task.vae_name)
            pipeline.set_clip_skip(async_task.clip_skip)
        else:
            pipeline.reload_expansion()
        if advance_progress:
            current_progress += 1

        if config.default_extra_variation:
            progressbar(async_task, current_progress, 'Processing the prompts, "Extra Variation" randomness active...')
        else:
            progressbar(async_task, current_progress, 'Processing the prompts...')
        tasks = []
        for i in range(image_quantity):
            if i>0 and config.default_extra_variation: # extra_variation does not apply to the initial image
                ev = datetime.now().microsecond
                if (ev % 2) == 0:
                    ev = ev*20
                elif (ev % 3) == 0:
                    ev = ev*30
                elif (ev % 5) == 0:
                     ev = ev*50
                else:
                     ev = ev*100
                ev = ev + ev_base # the additional increment added to the seed is cumulative
                ev_base = ev      # update the base for the next cycle
            else:
                ev = 0  # set "extra_variation" to a neutral value
                ev_base = ev

            if disable_seed_increment:
                task_seed = async_task.seed % (constants.MAX_SEED + 1)
                wild_seed = (async_task.seed + i + ev) % (constants.MAX_SEED + 1)  # always increment seed for wildcards
            else:
                task_seed = (async_task.seed + i + ev) % (constants.MAX_SEED + 1)  # randint is inclusive, % is not
                wild_seed = task_seed
#            print(f'Wildcard Seed: {wild_seed}') perhaps this value should be recorded in the log

            task_rng = random.Random(wild_seed)
            task_prompt = apply_wildcards(prompt, task_rng, i, async_task.read_wildcards_in_order)
            task_prompt = apply_arrays(task_prompt, i)
            task_negative_prompt = apply_wildcards(negative_prompt, task_rng, i, async_task.read_wildcards_in_order)
            task_extra_positive_prompts = [apply_wildcards(pmt, task_rng, i, async_task.read_wildcards_in_order) for pmt
                                           in
                                           extra_positive_prompts]
            task_extra_negative_prompts = [apply_wildcards(pmt, task_rng, i, async_task.read_wildcards_in_order) for pmt
                                           in
                                           extra_negative_prompts]

            positive_basic_workloads = []
            negative_basic_workloads = []

            task_styles = async_task.style_selections.copy()
            if use_style:
                placeholder_replaced = False

                for j, s in enumerate(task_styles):
                    if s == random_style_name:
                        s = get_random_style(task_rng)
                        task_styles[j] = s
                    p, n, style_has_placeholder = apply_style(s, positive=task_prompt)
                    if style_has_placeholder:
                        placeholder_replaced = True
                    positive_basic_workloads = positive_basic_workloads + p
                    negative_basic_workloads = negative_basic_workloads + n

                if not placeholder_replaced:
                    positive_basic_workloads = [task_prompt] + positive_basic_workloads
            else:
                positive_basic_workloads.append(task_prompt)

            negative_basic_workloads.append(task_negative_prompt)  # Always use independent workload for negative.

            positive_basic_workloads = positive_basic_workloads + task_extra_positive_prompts
            negative_basic_workloads = negative_basic_workloads + task_extra_negative_prompts

            positive_basic_workloads = remove_empty_str(positive_basic_workloads, default=task_prompt)
            negative_basic_workloads = remove_empty_str(negative_basic_workloads, default=task_negative_prompt)

            tasks.append(dict(
                task_seed=task_seed,
                task_prompt=task_prompt,
                task_negative_prompt=task_negative_prompt,
                positive=positive_basic_workloads,
                negative=negative_basic_workloads,
                expansion='',
                c=None,
                uc=None,
                positive_top_k=len(positive_basic_workloads),
                negative_top_k=len(negative_basic_workloads),
                log_positive_prompt='\n'.join([task_prompt] + task_extra_positive_prompts),
                log_negative_prompt='\n'.join([task_negative_prompt] + task_extra_negative_prompts),
                styles=task_styles
            ))
        if use_expansion:
            if advance_progress:
                current_progress += 1
            for i, t in enumerate(tasks):
                print()
                progressbar(async_task, current_progress, f'Preparing Fooocus text #{i + 1}...')

                # 1. Safe fallback for the substyle
                substyle = getattr(config, 'v2_substyle', 'Default')

                # 2. Grab the IC-Light flag directly from the task data (no recalculation needed)
                # We check the 'ui_options' dict we tucked into the task earlier.
                iclight_active = t.get('ui_options', {}).get('iclight_enable', False)

                # 3. Determine if the prefix anchor should be applied
                use_anchor = substyle not in ['Default', 'Unlit'] and not iclight_active

                if use_anchor:
                    anchor = substyle.replace("_", " ")
                    # Seed the GPT-2 engine with the anchor
                    seed_prompt = f"{t['task_prompt']}, {anchor},"
                    expansion = pipeline.final_expansion(seed_prompt, t['task_seed'])
                else:
                    # Clean run for Default, Unlit, or IC-Light modes
                    expansion = pipeline.final_expansion(t['task_prompt'], t['task_seed'])

                interpret('[Worker] Prompt Expansion:', expansion)
                t['expansion'] = expansion
                t['positive'] = copy.deepcopy(t['positive']) + [expansion]

        if async_task.task_class in ['Fooocus']:
            if advance_progress:
                current_progress += 1
            for i, t in enumerate(tasks):
                progressbar(async_task, current_progress, f'Encoding positive #{i + 1}...')
                t['c'] = pipeline.clip_encode(texts=t['positive'], pool_top_k=t['positive_top_k'])
            if advance_progress:
                current_progress += 1
            for i, t in enumerate(tasks):
                if abs(float(async_task.cfg_scale) - 1.0) < 1e-4:
                    t['uc'] = pipeline.clone_cond(t['c'])
                else:
                    progressbar(async_task, current_progress, f'Encoding negative #{i + 1}...')
                    t['uc'] = pipeline.clip_encode(texts=t['negative'], pool_top_k=t['negative_top_k'])
        return tasks, use_expansion, loras, current_progress

    def apply_freeu(async_task):
        interpret('FreeU is enabled!')
        pipeline.final_unet = core.apply_freeu(
            pipeline.final_unet,
            async_task.freeu_b1,
            async_task.freeu_b2,
            async_task.freeu_s1,
            async_task.freeu_s2
        )

    def patch_discrete(unet, scheduler_name):
        return core.opModelSamplingDiscrete.patch(unet, scheduler_name, False)[0]

    def patch_edm(unet, scheduler_name):
        return core.opModelSamplingContinuousEDM.patch(unet, scheduler_name, 120.0, 0.002)[0]

    def patch_samplers(async_task):
        final_scheduler_name = async_task.scheduler_name

        if async_task.scheduler_name in ['lcm', 'tcd']:
            final_scheduler_name = 'sgm_uniform'
            if pipeline.final_unet is not None:
                pipeline.final_unet = patch_discrete(pipeline.final_unet, async_task.scheduler_name)
            if pipeline.final_refiner_unet is not None:
                pipeline.final_refiner_unet = patch_discrete(pipeline.final_refiner_unet, async_task.scheduler_name)

        elif async_task.scheduler_name == 'edm_playground_v2.5':
            final_scheduler_name = 'karras'
            if pipeline.final_unet is not None:
                pipeline.final_unet = patch_edm(pipeline.final_unet, async_task.scheduler_name)
            if pipeline.final_refiner_unet is not None:
                pipeline.final_refiner_unet = patch_edm(pipeline.final_refiner_unet, async_task.scheduler_name)

        return final_scheduler_name

    def set_hyper_sd_defaults(async_task, current_progress, advance_progress=False):
        interpret('Using', 'Hyper-SD')
        if advance_progress:
            current_progress += 1
        progressbar(async_task, current_progress, 'Downloading Hyper-SD components...')
        async_task.performance_loras += [(loader.download_sdxl_hyper_sd_lora(), 0.8)]
        if async_task.refiner_model_name != 'None':
            interpret('Refiner disabled in Hyper-SD mode.')
        async_task.refiner_model_name = 'None'
        async_task.sampler_name = 'dpmpp_sde_gpu'
        async_task.scheduler_name = 'karras'
        async_task.sharpness = 0.0
        async_task.cfg_scale = 1.0
        async_task.adaptive_cfg = 1.0
        async_task.refiner_switch = 1.0
        async_task.adm_scaler_positive = 1.0
        async_task.adm_scaler_negative = 1.0
        async_task.adm_scaler_end = 0.0
        return current_progress

    def set_lightning_defaults(async_task, current_progress, advance_progress=False):
        interpret('Using Lightning mode')
        if advance_progress:
            current_progress += 1
        progressbar(async_task, 1, 'Downloading Lightning components...')
        async_task.performance_loras += [(loader.download_sdxl_lightning_lora(), 1.0)]
        if async_task.refiner_model_name != 'None':
            interpret('Refiner disabled in Lightning mode.')
        async_task.refiner_model_name = 'None'
        async_task.sampler_name = 'euler'
        async_task.scheduler_name = 'sgm_uniform'
        async_task.sharpness = 0.0
        async_task.cfg_scale = 1.0
        async_task.adaptive_cfg = 1.0
        async_task.refiner_switch = 1.0
        async_task.adm_scaler_positive = 1.0
        async_task.adm_scaler_negative = 1.0
        async_task.adm_scaler_end = 0.0
        return current_progress

    def set_lcm_defaults(async_task, current_progress, advance_progress=False):
        interpret('Using', 'LCM')
        if advance_progress:
            current_progress += 1
        progressbar(async_task, 1, 'Downloading LCM components ...')
        async_task.performance_loras += [(loader.download_sdxl_lcm_lora(), 1.0)]
        if async_task.refiner_model_name != 'None':
            interpret(f'Refiner disabled in', 'LCM')
        async_task.refiner_model_name = 'None'
        async_task.sampler_name = 'lcm'
        async_task.scheduler_name = 'lcm'
        async_task.sharpness = 0.0
        async_task.cfg_scale = 1.0
        async_task.adaptive_cfg = 1.0
        async_task.refiner_switch = 1.0
        async_task.adm_scaler_positive = 1.0
        async_task.adm_scaler_negative = 1.0
        async_task.adm_scaler_end = 0.0
        return current_progress

    def apply_image_input(async_task, base_model_additional_loras, clip_vision_path, controlnet_canny_path,
            controlnet_cpds_path, goals, inpaint_head_model_path, inpaint_image, inpaint_mask,
            inpaint_parameterized,  ip_adapter_face_path, ip_adapter_path, ip_negative_path,
            skip_prompt_processing, use_synthetic_refiner):
        if (async_task.current_tab == 'uov' or (
                async_task.current_tab == 'ip' and async_task.mixing_image_prompt_and_vary_upscale)) \
                and async_task.uov_method != flags.disabled.casefold() and async_task.uov_input_image is not None:
            async_task.uov_input_image, skip_prompt_processing, async_task.steps = prepare_upscale(
                async_task, goals, async_task.uov_input_image, async_task.uov_method, async_task.performance_selection,
                async_task.steps, 1, skip_prompt_processing=skip_prompt_processing)
        if (async_task.current_tab == 'inpaint' or (
                async_task.current_tab == 'ip' and async_task.mixing_image_prompt_and_inpaint)) \
                and isinstance(async_task.inpaint_input_image, dict):
            inpaint_image = async_task.inpaint_input_image['image']
            inpaint_mask = async_task.inpaint_input_image['mask'][:, :, 0]

            if async_task.inpaint_advanced_masking_checkbox:
                if isinstance(async_task.inpaint_mask_image_upload, dict):
                    if (isinstance(async_task.inpaint_mask_image_upload['image'], np.ndarray)
                            and isinstance(async_task.inpaint_mask_image_upload['mask'], np.ndarray)
                            and async_task.inpaint_mask_image_upload['image'].ndim == 3):
                        async_task.inpaint_mask_image_upload = np.maximum(
                            async_task.inpaint_mask_image_upload['image'],
                            async_task.inpaint_mask_image_upload['mask'])
                if isinstance(async_task.inpaint_mask_image_upload,
                              np.ndarray) and async_task.inpaint_mask_image_upload.ndim == 3:
                    H, W, C = inpaint_image.shape
                    async_task.inpaint_mask_image_upload = resample_image(async_task.inpaint_mask_image_upload, width=W, height=H)
                    async_task.inpaint_mask_image_upload = np.mean(async_task.inpaint_mask_image_upload, axis=2)
                    async_task.inpaint_mask_image_upload = (async_task.inpaint_mask_image_upload > 127).astype(
                        np.uint8) * 255
                    inpaint_mask = np.maximum(inpaint_mask, async_task.inpaint_mask_image_upload)

            if int(async_task.inpaint_erode_or_dilate) != 0:
                inpaint_mask = erode_or_dilate(inpaint_mask, async_task.inpaint_erode_or_dilate)

            if async_task.invert_mask_checkbox:
                inpaint_mask = 255 - inpaint_mask

            inpaint_image = HWC3(inpaint_image)
            if isinstance(inpaint_image, np.ndarray) and isinstance(inpaint_mask, np.ndarray) \
                    and (np.any(inpaint_mask > 127) or len(async_task.outpaint_selections) > 0):
                progressbar(async_task, 1, 'Downloading upscale models...')
                loader.download_upscale_model()
                if inpaint_parameterized:
                    progressbar(async_task, 1, 'Downloading inpainter...')
                    inpaint_head_model_path, inpaint_patch_model_path = loader.download_inpaint_models(
                        async_task.inpaint_engine)
                    base_model_additional_loras += [(inpaint_patch_model_path, 1.0)]
                    interpret('Current Inpaint model is:', inpaint_patch_model_path)
                    if async_task.refiner_model_name == 'None':
                        use_synthetic_refiner = True
                        async_task.refiner_switch = 0.8
                else:
                    inpaint_head_model_path, inpaint_patch_model_path = None, None
                    interpret('Parameterized inpaint is disabled')
                if async_task.inpaint_additional_prompt != '':
                    if async_task.prompt == '':
                        async_task.prompt = async_task.inpaint_additional_prompt
                    else:
                        async_task.prompt = async_task.inpaint_additional_prompt + '\n' + async_task.prompt
                goals.append('inpaint')
        if async_task.current_tab == 'ip' or \
                async_task.mixing_image_prompt_and_vary_upscale or \
                async_task.mixing_image_prompt_and_inpaint:
            goals.append('cn')
            progressbar(async_task, 1, 'Downloading control models...')
            if len(async_task.cn_tasks[flags.cn_canny]) > 0:
                controlnet_canny_path = loader.download_controlnet_canny()
            if len(async_task.cn_tasks[flags.cn_cpds]) > 0:
                controlnet_cpds_path = loader.download_controlnet_cpds()
            if len(async_task.cn_tasks[flags.cn_ip]) > 0:
                clip_vision_path, ip_negative_path, ip_adapter_path = loader.download_ip_adapters('ip')
            if len(async_task.cn_tasks[flags.cn_ip_face]) > 0:
                clip_vision_path, ip_negative_path, ip_adapter_face_path = loader.download_ip_adapters(
                    'face')
        if async_task.current_tab == 'enhance' and async_task.enhance_input_image is not None:
            goals.append('enhance')
            skip_prompt_processing = True
            async_task.enhance_input_image = HWC3(async_task.enhance_input_image)
        return base_model_additional_loras, clip_vision_path, controlnet_canny_path, controlnet_cpds_path, inpaint_head_model_path, inpaint_image, inpaint_mask, ip_adapter_face_path, ip_adapter_path, ip_negative_path, skip_prompt_processing, use_synthetic_refiner

    def prepare_upscale(async_task, goals, uov_input_image, uov_method, performance, steps, current_progress,
                        advance_progress=False, skip_prompt_processing=False):
        uov_input_image = HWC3(uov_input_image)
        if 'vary' in uov_method:
            goals.append('vary')
        elif 'upscale' in uov_method:
            goals.append('upscale')
            if 'fast' in uov_method:
                skip_prompt_processing = True
                steps = 0
            else:
                steps = performance.steps_uov()

            if advance_progress:
                current_progress += 1
            progressbar(async_task, current_progress, 'Downloading upscale models...')
            loader.download_upscale_model()
        return uov_input_image, skip_prompt_processing, steps

    def prepare_enhance_prompt(prompt: str, fallback_prompt: str):
        if safe_str(prompt) == '' or len(remove_empty_str([safe_str(p) for p in prompt.splitlines()], default='')) == 0:
            prompt = fallback_prompt
        return prompt

    def stop_processing(async_task, processing_start_time):
        async_task.processing = False
        processing_time = time.perf_counter() - processing_start_time
        interpret('Total processing time in seconds:', f'{processing_time:.2f}')
        if async_task.task_class in flags.comfy_classes:
            if async_task.comfyd_active_checkbox:
                comfyd.finished()
            else:
                comfyd.stop()

    def process_enhance(all_steps,
        async_task, callback, controlnet_canny_path, controlnet_cpds_path,
        current_progress, current_task_id, denoising_strength,
        inpaint_disable_initial_latent, inpaint_engine,
        inpaint_respective_field, inpaint_strength, prompt,
        negative_prompt, final_scheduler_name, goals, height,
        img, mask, preparation_steps, steps, switch, tiled,
        total_count, use_expansion, use_style, use_synthetic_refiner,
        width, show_intermediate_results=True, persist_image=True):
        base_model_additional_loras = []
        inpaint_head_model_path = None
        inpaint_parameterized = inpaint_engine != 'None'  # inpaint_engine = None, improve detail
        initial_latent = None

        prompt = prepare_enhance_prompt(prompt, async_task.prompt)
        negative_prompt = prepare_enhance_prompt(negative_prompt, async_task.negative_prompt)

        if 'vary' in goals:
            img, denoising_strength, initial_latent, width, height, current_progress = apply_vary(
                async_task, async_task.enhance_uov_method, denoising_strength, img, switch, current_progress)
        if 'upscale' in goals:
            direct_return, img, denoising_strength, initial_latent, tiled, width, height, current_progress = apply_upscale(
                async_task, img, async_task.enhance_uov_method, switch, current_progress)
            if direct_return:
                d = [('Image Type', 'image_type', 'Upscale 2x Fast')]
                if config.default_black_out_nsfw or async_task.black_out_nsfw:
                    progressbar(async_task, current_progress, 'Checking for NSFW content...')
                    img = default_censor(img)
                progressbar(async_task, current_progress, f'Saving image {current_task_id + 1}/{total_count} to system...')
                uov_image_path = log(img, d, output_format=async_task.output_format, persist_image=persist_image)
                yield_result(async_task, uov_image_path, current_progress,
                    async_task.black_out_nsfw, False,
                    do_not_show_finished_images=not show_intermediate_results)
                return current_progress, img, prompt, negative_prompt

        if 'inpaint' in goals and inpaint_parameterized:
            progressbar(async_task, current_progress, 'Downloading inpainter...')
            inpaint_head_model_path, inpaint_patch_model_path = loader.download_inpaint_models(
                inpaint_engine)
            if inpaint_patch_model_path not in base_model_additional_loras:
                base_model_additional_loras += [(inpaint_patch_model_path, 1.0)]
        progressbar(async_task, current_progress, 'Preparing enhance prompts...')
        # positive and negative conditioning aren't available here anymore, process prompt again
        tasks_enhance, use_expansion, loras, current_progress = process_prompt(
            async_task, prompt, negative_prompt, base_model_additional_loras, 1, True,
            use_expansion, use_style, use_synthetic_refiner, current_progress)
        task_enhance = tasks_enhance[0]
        # TODO could support vary, upscale and CN in the future
        # if 'cn' in goals:
        #     apply_control_nets(async_task, height, ip_adapter_face_path, ip_adapter_path, width)
        if async_task.freeu_enabled:
            apply_freeu(async_task)
        patch_samplers(async_task)
        if 'inpaint' in goals:
            denoising_strength, initial_latent, width, height, current_progress = apply_inpaint(
                async_task, None, inpaint_head_model_path, img, mask,
                inpaint_parameterized, inpaint_strength,
                inpaint_respective_field, switch, inpaint_disable_initial_latent,
                current_progress, True)
        imgs, img_paths, current_progress = process_task(all_steps,
                async_task, callback, controlnet_canny_path,
                controlnet_cpds_path, current_task_id, denoising_strength,
                final_scheduler_name, goals, initial_latent, steps, switch,
                task_enhance['c'], task_enhance['uc'], task_enhance, loras,
                tiled, use_expansion, width, height, current_progress,
                preparation_steps, total_count, show_intermediate_results,
                persist_image)

        del task_enhance['c'], task_enhance['uc']  # Save memory
        return current_progress, imgs[0], prompt, negative_prompt

    def enhance_upscale(all_steps, async_task, base_progress, callback, controlnet_canny_path, controlnet_cpds_path,
            current_task_id, denoising_strength, done_steps_inpainting, done_steps_upscaling, enhance_steps,
            prompt, negative_prompt, final_scheduler_name, height, img, preparation_steps, switch, tiled,
            total_count, use_expansion, use_style, use_synthetic_refiner, width, persist_image=True):
        # reset inpaint worker to prevent tensor size issues and not mix upscale and inpainting
        inpaint_worker.current_task = None

        current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * (done_steps_upscaling + done_steps_inpainting))
        goals_enhance = []
        img, skip_prompt_processing, steps = prepare_upscale(
            async_task, goals_enhance, img, async_task.enhance_uov_method, async_task.performance_selection,
            enhance_steps, current_progress)
        steps, _, _, _ = apply_overrides(async_task, steps, height, width)
        exception_result = ''
        if len(goals_enhance) > 0:
            try:
                current_progress, img, prompt, negative_prompt = process_enhance(
                    all_steps, async_task, callback, controlnet_canny_path,
                    controlnet_cpds_path, current_progress, current_task_id, denoising_strength, False,
                    'None', 0.0, 0.0, prompt, negative_prompt, final_scheduler_name,
                    goals_enhance, height, img, None, preparation_steps, steps, switch, tiled, total_count,
                    use_expansion, use_style, use_synthetic_refiner, width, persist_image=persist_image)

            except model_management.InterruptProcessingException:
                if async_task.last_stop == 'skip':
                    interpret('User skipped')
                    async_task.last_stop = False
                    # also skip all enhance steps for this image, but add the steps to the progress bar
                    if async_task.enhance_uov_processing_order == flags.enhancement_uov_before:
                        done_steps_inpainting += len(async_task.enhance_ctrls) * enhance_steps
                    exception_result = 'continue'
                else:
                    interpret('User stopped')
                    exception_result = 'break'
            finally:
                done_steps_upscaling += steps
        return current_task_id, done_steps_inpainting, done_steps_upscaling, img, exception_result

    @torch.no_grad()
    @torch.inference_mode()
    def handler(async_task: AsyncTask):
        preparation_start_time = time.perf_counter()
        async_task.processing = True
        common.last_speed = ''

        # Only run this check if the user is actively
        # using Auto-Masking (text-based masking)
        if getattr(common, 'is_auto_masking', False):

            missing_automask_files = []

            # Check for GroundingDINO Swin Transformer
            dino_file = util.get_file_from_folder_list('groundingdino_swint_ogc.pth', common.paths_inpaint)
            dino_path = Path(dino_file) if dino_file else (loader.get_write_directory(common.paths_inpaint) / 'groundingdino_swint_ogc.pth')
            if not loader.is_file_complete(dino_path, 'https://huggingface.co/ShilongLiu/GroundingDINO/resolve/main/groundingdino_swint_ogc.pth'):
                missing_automask_files.append('dino')

            # Check for the BERT text encoder
            llms_root = Path(getattr(common, 'path_llms', Path.cwd() / 'models' / 'llms'))
            bert_file = llms_root / 'bert-base-uncased' / 'model.safetensors'
            if not loader.is_file_complete(bert_file, 'https://huggingface.co/google-bert/bert-base-uncased/resolve/main/model.safetensors'):
                missing_automask_files.append('bert')

            if missing_automask_files:
                # Update the Gradio progress bar
                down_msg = interpret('Downloading Auto-Masking language models...', silent=True)
                async_task.yields.append(['preview', (1, down_msg, None)])

                if 'dino' in missing_automask_files:
                    loader.download_groundingdino_model()
                if 'bert' in missing_automask_files:
                    loader.download_bert_model()

                # Refresh the model cache in memory
                common.MODELS_INFO.refresh_from_path()


        if common.comfy_active:

            # Check if the UltraSharp
            # upscaler is missing or incomplete
            ultrasharp_path = loader.get_write_directory(common.path_upscale_models) / '4x-UltraSharp.pth'
            if not loader.is_file_complete(
                ultrasharp_path,
                'https://huggingface.co/lokcx/4x-Ultrasharp/resolve/main/4x-UltraSharp.pth'
            ):
                # Update the Gradio progress bar
                down_msg = interpret('Downloading the UltraSharp upscaler...', silent=True)
                async_task.yields.append(['preview', (1, down_msg, None)])

                loader.download_ultrasharp_model()

                # Refresh the model cache in memory so Comfy's upscale nodes can find it
                common.MODELS_INFO.refresh_from_path()


            # Scan active Image Prompt slots to see
            # if the user is using InstantID or PuLID
            face_analysis_active = False
            for slot in config.ip_slots:
                if slot['image'] is not None and slot['type'] in ['InstantID', 'PuLID']:
                    face_analysis_active = True
                    break

            if face_analysis_active:
                # Check if any of the core ONNX files
                # are missing or incomplete in the antelopev2 dir
                insightface_root = Path(getattr(common, 'path_insightface', Path.cwd() / 'models' / 'insightface'))
                antelope_dir = insightface_root / 'models' / 'antelopev2'

                missing_antelope = False
                for f in ['1k3d68.onnx', '2d106det.onnx', 'genderage.onnx', 'glintr100.onnx', 'scrfd_10g_bnkps.onnx']:
                    if not loader.is_file_complete(
                        antelope_dir / f,
                        f'https://huggingface.co/monas/InstantID/resolve/main/models/antelopev2/{f}'
                    ):
                        missing_antelope = True
                        break

                if missing_antelope:
                    # Update the Gradio progress bar
                    down_msg = interpret('Downloading Face Analysis models...', silent=True)
                    async_task.yields.append(['preview', (1, down_msg, None)])

                    loader.download_antelope_models()

                    # Refresh the model cache in memory
                    # so the backend can find them
                    common.MODELS_INFO.refresh_from_path()

            # Scan active Image Prompt slots
            # to see if FaceID is being used
            faceid_active = False
            for slot in config.ip_slots:
                # If a slot contains an image and
                # its control type is set to FaceID
                if slot['image'] is not None and slot['type'] == 'FaceID':
                    faceid_active = True
                    break

            if faceid_active:
                # Check if the companion LoRA is missing or incomplete
                faceid_file = util.get_file_from_folder_list('ip-adapter-faceid-plusv2_sdxl_lora.safetensors', common.paths_loras)
                faceid_path = Path(faceid_file) if faceid_file else (loader.get_write_directory(common.paths_loras) / 'ip-adapter-faceid-plusv2_sdxl_lora.safetensors')
                if not loader.is_file_complete(
                    faceid_path,
                    'https://huggingface.co/h94/IP-Adapter-FaceID/resolve/main/ip-adapter-faceid-plusv2_sdxl_lora.safetensors'
                ):
                    # Update the Gradio progress bar
                    down_msg = interpret('Downloading FaceID LoRA...', silent=True)
                    async_task.yields.append(['preview', (1, down_msg, None)])

                    # Execute the clean, pathlib-safe download
                    loader.download_faceid_lora()

                    # Refresh the model cache in memory so the backend can find it
                    common.MODELS_INFO.refresh_from_path()


            # Scan active Image Prompt slots
            # to see if PuLID is being used
            pulid_active = False
            for slot in config.ip_slots:
                if slot['image'] is not None and slot['type'] == 'PuLID':
                    pulid_active = True
                    break

            if pulid_active:
                # We need to ensure both PuLID files are on disk
                missing_pulid_files = []

                # Check 1: The heavy EVA-CLIP visual encoder (3.6 GB)
                eva_path = loader.get_write_directory(common.path_clip) / 'EVA02_CLIP_L_336_psz14_s6B.pt'
                if not loader.is_file_complete(
                    eva_path,
                    'https://huggingface.co/QuanSun/EVA-CLIP/resolve/main/EVA02_CLIP_L_336_psz14_s6B.pt'
                ):
                    missing_pulid_files.append('eva_clip')

                # Check 2: The Flux PuLID weight file (1.14 GB)
                pulid_path = loader.get_write_directory(getattr(common, 'paths_pulid', Path.cwd() / 'models' / 'pulid')) / 'pulid_flux_v0.9.1.safetensors'
                if not loader.is_file_complete(
                    pulid_path,
                    'https://huggingface.co/guozinan/PuLID/resolve/main/pulid_flux_v0.9.1.safetensors'
                ):
                    missing_pulid_files.append('flux_weight')

                if missing_pulid_files:
                    # Update the Gradio progress bar
                    down_msg = interpret('Downloading PuLID face-swap models...', silent=True)
                    async_task.yields.append(['preview', (1, down_msg, None)])

                    # Execute the respective downloads
                    if 'eva_clip' in missing_pulid_files:
                        loader.download_eva_clip_model()
                    if 'flux_weight' in missing_pulid_files:
                        loader.download_pulid_flux_model()

                    # Refresh the model cache in memory so the backend can find them
                    common.MODELS_INFO.refresh_from_path()

        # --- LAZY PRESET DOWNLOADER ---
        # Automatically downloads missing preset assets
        # (checkpoints, vaes, clips, loras)
        # when the user clicks Generate
        if common.preset_content:
            try:
                from modules.ui_support import download_models
                from modules.preset_support import parse_meta_from_preset

                preset_prepared = parse_meta_from_preset(common.preset_content, sync_globals=False)
                default_model = preset_prepared.get('base_model')
                previous_default_models = preset_prepared.get('previous_default_models', [])
                checkpoint_downloads = preset_prepared.get('checkpoint_downloads', {})
                embeddings_downloads = preset_prepared.get('embeddings_downloads', {})
                lora_downloads = preset_prepared.get('lora_downloads', {})
                vae_downloads = preset_prepared.get('vae_downloads', {})
                clip_downloads = preset_prepared.get('clip_downloads', {})

                # Update the Gradio progress bar
                down_msg = interpret('Checking & downloading models...', silent=True)
                # 'preview' = intermediate result
                # '1' starts the progress bar at 1
                # 'None' = do not display a new image
                async_task.yields.append(['preview', (1, down_msg, None)])

                # Execute the secure, automated download
                download_models(
                    default_model, previous_default_models,
                    checkpoint_downloads, embeddings_downloads,
                    lora_downloads, vae_downloads, clip_downloads
                )
                # Rescan disk immediately so newly
                # downloaded preset files are indexed
                common.MODELS_INFO.refresh_from_path()
            except Exception as e:
                interpret(f'[Worker] Warning: Preset lazy downloader failed:', e)

        # --- ON-DEMAND CURATED VAE DOWNLOADER ---
        # Automatically downloads missing curated VAEs
        # selected in the VAE Profile dropdown
        if async_task.vae_name and async_task.vae_name != 'Default (model)':
            clean_vae = flags.extract_vae_filename(async_task.vae_name)
            # Sanitize the task's VAE name so all downstream
            # pipelines receive the clean filename
            async_task.vae_name = clean_vae

            vae_disk_path = Path(common.path_vae) / clean_vae
            catalog = {
                **flags.SDXL_VAES,
                **flags.SD15_VAES,
                **flags.FLUX_VAES,
                **flags.SD3_VAES,
                **flags.KREA_VAES
            }
            download_url = None
            for label, url in catalog.items():
                if flags.extract_vae_filename(label) == clean_vae:
                    download_url = url
                    break

            if download_url and not loader.is_file_complete(vae_disk_path, download_url):
                down_msg = interpret('Downloading VAE profile...', silent=True)
                async_task.yields.append(['preview', (1, down_msg, None)])
                loader.load_file_from_url(
                    url=download_url,
                    model_dir=str(Path(common.path_vae)),
                    file_name=clean_vae
                )
                common.MODELS_INFO.refresh_from_path()
        # ----------------------------------------

        model_management.print_memory_info()
        interpret(f'[Worker] Task Class: {async_task.task_class}, Task Name: {async_task.task_name}, Workflow: {async_task.task_method}')

        if async_task.task_class in flags.comfy_classes:
            if common.is_legacy_gpu and not common.force_compatibility:
                print('\033[1;33m', end='')
                interpret('{Worker} Lockout Bypass in effect...')
                print('\033[0m', end='')
            interpret('[Worker] Enabled Comfyd Backend')
            comfyd.start()
        else:
            interpret('[Worker] Enabled Fooocus Backend')
            comfyd.stop()

        # Define supported language groupings
        # matching your active UI language codes
        english_langs = ['en', 'en_uk']
        # 'zt' is the traditional
        # Chinese code used by Argos
        chinese_langs = ['zh', 'zt']
        exempt_langs = english_langs + chinese_langs

        # Determine if prompt translation is
        # required based on text encoder capabilities
        should_translate = False

        if args_manager.args.language not in exempt_langs:
            # All other foreign languages (e.g.
            # Spanish) must be translated to English
            should_translate = True
        elif args_manager.args.language in chinese_langs:
            # Chinese (simplified 'zh' or traditional
            # 'zt') must be translated to English for
            # standard models, but must remain
            # untranslated for bilingual/Chinese
            # models (Kolors+, HyDiT+ or Z-Image)
            # First detect if the active generation is
            # running a Z-Image workflow (ZIB_ or ZIT_)
            is_z_image = False
            if isinstance(async_task.task_method, str):
                is_z_image = any(prefix in async_task.task_method for prefix in ['ZIB_', 'ZIT_'])
            if async_task.task_class not in ['HyDiT+', 'Kolors+'] and not is_z_image:
                should_translate = True

        if should_translate:
            async_task.prompt = render(async_task.prompt, True)
            async_task.negative_prompt = render(async_task.negative_prompt, True)

        async_task.outpaint_selections = [o.lower() for o in async_task.outpaint_selections]
        base_model_additional_loras = []
        async_task.uov_method = async_task.uov_method.casefold()
        async_task.enhance_uov_method = async_task.enhance_uov_method.casefold()

        if fooocus_expansion in async_task.style_selections:
            use_expansion = True
            async_task.style_selections.remove(fooocus_expansion)
        else:
            use_expansion = False

        use_style = len(async_task.style_selections) > 0

        if async_task.base_model_name == async_task.refiner_model_name:
            # do not complain about Kolors,
            # it does not have a base model file:
            if async_task.base_model_name != '':
                interpret('The Refiner is disabled because the base model and the refiner are same')
            async_task.refiner_model_name = 'None'

        current_progress = 0
        if async_task.performance_selection == Performance.Extreme_Speed:
            set_lcm_defaults(async_task, current_progress, advance_progress=True)
        elif async_task.performance_selection == Performance.Lightning:
            set_lightning_defaults(async_task, current_progress, advance_progress=True)
        elif async_task.performance_selection == Performance.Hyper_SD:
            set_hyper_sd_defaults(async_task, current_progress, advance_progress=True)
        print()
        interpret('[Worker] Positive Prompt =', async_task.prompt)
        if async_task.negative_prompt != '':
            interpret('[Worker] Negative Prompt =', async_task.negative_prompt)
        print()
        interpret('[Worker] Resolution =', async_task.aspect_ratios_selection)
        interpret('[Worker] Adaptive CFG =', async_task.adaptive_cfg)
        interpret('[Worker] Sampling Sharpness =', async_task.sharpness)
        interpret('[Worker] VAE =', async_task.vae_name)
        interpret('[Worker] VAE Sharpness =', async_task.vae_sharpness)
        interpret('[Worker] Luminance =', async_task.luminance)
        interpret('[Worker] CLIP Skip =', async_task.clip_skip)
        interpret('[Worker] ControlNet Softness =', async_task.controlnet_softness)
        interpret(f'[Worker] ADM Scale =', f'{async_task.adm_scaler_positive}:{async_task.adm_scaler_negative}:{async_task.adm_scaler_end}')
        interpret('[Worker] Seed =', async_task.seed)

        apply_patch_settings(async_task)

        interpret('Guidance Scale', '(CFG) ' + str(async_task.cfg_scale))

        initial_latent = None
        denoising_strength = 1.0
        tiled = False


        width, height = AR_split(async_task.aspect_ratios_selection)
        width, height = int(width), int(height)

        skip_prompt_processing = False

        inpaint_worker.current_task = None
        inpaint_parameterized = async_task.inpaint_engine != 'None'
        inpaint_image = None
        inpaint_mask = None
        inpaint_head_model_path = None

        use_synthetic_refiner = False

        controlnet_canny_path = None
        controlnet_cpds_path = None
        clip_vision_path, ip_negative_path, ip_adapter_path, ip_adapter_face_path = None, None, None, None

        goals = []
        tasks = []
        current_progress = 1

        if async_task.input_image_checkbox:
            base_model_additional_loras, clip_vision_path, controlnet_canny_path, controlnet_cpds_path, inpaint_head_model_path, inpaint_image, inpaint_mask, ip_adapter_face_path, ip_adapter_path, ip_negative_path, skip_prompt_processing, use_synthetic_refiner = apply_image_input(
                async_task, base_model_additional_loras, clip_vision_path, controlnet_canny_path, controlnet_cpds_path,
                goals, inpaint_head_model_path, inpaint_image, inpaint_mask, inpaint_parameterized, ip_adapter_face_path,
                ip_adapter_path, ip_negative_path, skip_prompt_processing, use_synthetic_refiner)

        # Load or unload CNs
        print()
        progressbar(async_task, current_progress, 'Loading control models...')
        pipeline.refresh_controlnets([controlnet_canny_path, controlnet_cpds_path])
        ip_adapter.load_ip_adapter(clip_vision_path, ip_negative_path, ip_adapter_path)
        ip_adapter.load_ip_adapter(clip_vision_path, ip_negative_path, ip_adapter_face_path)

        async_task.steps, switch, width, height = apply_overrides(async_task, async_task.steps, height, width)

        interpret('[Worker] Sampler =', async_task.sampler_name + ' - ' + async_task.scheduler_name)
        interpret('[Worker] Steps =', str(async_task.steps) + ' - ' + str(switch))

        progressbar(async_task, current_progress, 'Initializing...')

        loras = async_task.loras
        if not skip_prompt_processing:
            tasks, use_expansion, loras, current_progress = process_prompt(async_task,
                async_task.prompt, async_task.negative_prompt,
                base_model_additional_loras, async_task.image_quantity,
                async_task.disable_seed_increment, use_expansion, use_style,
                use_synthetic_refiner, current_progress, advance_progress=True)

        if len(goals) > 0:
            current_progress += 1
            progressbar(async_task, current_progress, 'Image processing...')

        should_enhance = async_task.enhance_checkbox and (async_task.enhance_uov_method != flags.disabled.casefold() or len(async_task.enhance_ctrls) > 0)

        if 'vary' in goals:
            async_task.uov_input_image, denoising_strength, initial_latent, width, height, current_progress = apply_vary(
                async_task, async_task.uov_method, denoising_strength, async_task.uov_input_image, switch,
                current_progress)

        if 'upscale' in goals:
            direct_return, async_task.uov_input_image, denoising_strength, initial_latent, tiled, width, height, current_progress = apply_upscale(
                async_task, async_task.uov_input_image, async_task.uov_method, switch, current_progress,
                advance_progress=True)
            if direct_return:
                d = [('Image Type', 'image_type', 'Upscale 2x Fast')]
                if config.default_black_out_nsfw or async_task.black_out_nsfw:
                    progressbar(async_task, 100, 'Checking for NSFW content...')
                    async_task.uov_input_image = default_censor(async_task.uov_input_image)
                progressbar(async_task, 100, 'Saving image to system...')
                uov_input_image_path = log(async_task.uov_input_image, d, output_format=async_task.output_format)
                yield_result(async_task, uov_input_image_path, 100, async_task.black_out_nsfw, False,
                             do_not_show_finished_images=True)
                return

        if 'inpaint' in goals:
            try:
                denoising_strength, initial_latent, width, height, current_progress = apply_inpaint(async_task,
                    initial_latent,
                    inpaint_head_model_path,
                    inpaint_image,
                    inpaint_mask,
                    inpaint_parameterized,
                    async_task.inpaint_strength,
                    async_task.inpaint_respective_field,
                    switch,
                    async_task.inpaint_disable_initial_latent,
                    current_progress,
                    advance_progress=True)
            except EarlyReturnException:
                interpret('[Worker] Early return error in Inpaint')
                return

        if 'cn' in goals:
            apply_control_nets(async_task, height, ip_adapter_face_path, ip_adapter_path, width, current_progress)
            if async_task.debugging_cn_preprocessor:
                return

        if async_task.freeu_enabled:
            apply_freeu(async_task)

        # async_task.steps can have value of uov steps here when upscale has been applied
        steps, _, _, _ = apply_overrides(async_task, async_task.steps, height, width)

        images_to_enhance = []
        if 'enhance' in goals:
            async_task.image_quantity = 1
            images_to_enhance += [async_task.enhance_input_image]
            height, width, _ = async_task.enhance_input_image.shape
            # input image already provided, processing is skipped
            steps = 0
            yield_result(async_task, async_task.enhance_input_image, current_progress, async_task.black_out_nsfw, False)

        all_steps = steps * async_task.image_quantity

        if async_task.enhance_checkbox and async_task.enhance_uov_method != flags.disabled.casefold():
            enhance_upscale_steps = async_task.performance_selection.steps()
            if 'upscale' in async_task.enhance_uov_method:
                if 'fast' in async_task.enhance_uov_method:
                    enhance_upscale_steps = 0
                else:
                    enhance_upscale_steps = async_task.performance_selection.steps_uov()
            enhance_upscale_steps, _, _, _ = apply_overrides(async_task, enhance_upscale_steps, height, width)
            enhance_upscale_steps_total = async_task.image_quantity * enhance_upscale_steps
            all_steps += enhance_upscale_steps_total

        if async_task.enhance_checkbox and len(async_task.enhance_ctrls) != 0:
            enhance_steps, _, _, _ = apply_overrides(async_task, async_task.original_steps, height, width)
            all_steps += async_task.image_quantity * len(async_task.enhance_ctrls) * enhance_steps

        all_steps = max(all_steps, 1)

        interpret('[Worker] Denoising Strength =', denoising_strength)

        if isinstance(initial_latent, dict) and 'samples' in initial_latent:
            log_shape = initial_latent['samples'].shape
        else:
            log_shape = f'Image Space {(height, width)}'

        interpret('[Worker] Initial Latent shape =', log_shape)

        preparation_time = time.perf_counter() - preparation_start_time
        interpret('Preparation time in seconds:', f'{preparation_time:.2f}')

        final_scheduler_name = patch_samplers(async_task)
        interpret('Using scheduler:', final_scheduler_name)

        if async_task.task_class == 'Fooocus':
            async_task.yields.append(['preview', (current_progress, 'Moving model to GPU...', None)])
        elif getattr(async_task, 'is_comfy_upscale', False) and getattr(async_task, 'is_auto_pag', False):
            async_task.yields.append(['preview', (current_progress, interpret('Processing Comfy PAG + Upscale Task...', '', True), None)])
        elif getattr(async_task, 'is_comfy_pag', False) and getattr(async_task, 'is_comfy_auto_upscale', False):
            async_task.yields.append(['preview', (current_progress, interpret('Processing Comfy PAG + Auto-Upscale Task...', '', True), None)])
        elif getattr(async_task, 'is_comfy_upscale', False):
            async_task.yields.append(['preview', (current_progress, interpret('Processing Comfy Upscale Task...', '', True), None)])
        elif getattr(async_task, 'is_comfy_pag', False):
            async_task.yields.append(['preview', (current_progress, interpret('Processing Comfy PAG Task...', '', True), None)])
        else:
            async_task.yields.append(['preview', (current_progress, f'Process {async_task.task_class} Task...', None)])

        processing_start_time = time.perf_counter()

        preparation_steps = current_progress
        total_count = async_task.image_quantity

        def callback(step, x0, x, total_steps, y):
            if step == 0:
                async_task.callback_steps = 0
            async_task.callback_steps += (100 - preparation_steps) / float(all_steps)
            async_task.yields.append(['preview', (
                int(current_progress + async_task.callback_steps),
                interpret(f'Sampling step {step + 1}/{total_steps}, image {current_task_id + 1}/{total_count}...','',True), y)])

        def callback_comfytask(step, total_steps, y, node_class=None):
            if step == 1:
                async_task.callback_steps = 1
            async_task.callback_steps += (100 - preparation_steps) / float(all_steps)

            is_pag_active = getattr(async_task, 'is_comfy_pag', False) or getattr(async_task, 'is_auto_pag', False)

            if node_class == 'UltimateSDUpscale':
                step_msg = interpret(f'Upscaling step {step}/{total_steps}, image {current_task_id + 1}/{total_count}...', '', True)
            elif node_class in ['KSampler', 'TiledKSampler', 'SamplerCustomAdvanced'] and is_pag_active:
                step_msg = interpret(f'PAG sampling step {step}/{total_steps}, image {current_task_id + 1}/{total_count}...', '', True)
            elif node_class is None and getattr(async_task, 'is_comfy_upscale', False):
                step_msg = interpret(f'Upscaling step {step}/{total_steps}, image {current_task_id + 1}/{total_count}...', '', True)
            else:
                step_msg = interpret(f'Sampling step {step + 1}/{total_steps}, image {current_task_id + 1}/{total_count}...', '', True)

            async_task.yields.append(['preview', (
                int(current_progress + async_task.callback_steps),
                step_msg, y)])


        def callback_hydittask(pipe, step, time_steps, callback_kwargs):
            from enhanced.latent_preview import get_previewer
            from ldm_patched.modules.latent_formats import SDXL as SDXL_format

            model_management.throw_exception_if_processing_interrupted()
            latents = callback_kwargs["latents"]
            preview_format = "JPEG"
            latent_format = SDXL_format()
            previewer = get_previewer(latent_format)
            y=previewer.decode_latent_to_preview_image(preview_format, latents)
            if step == 0:
                async_task.callback_steps = 0
            async_task.callback_steps += (100 - preparation_steps) / float(all_steps)
            async_task.yields.append(['preview', (
                int(current_progress + async_task.callback_steps),
                interpret(f'Sampling step {step + 1}/{steps}, image {current_task_id + 1}/{total_count}...','',True), y)])
            return callback_kwargs

        callback_function = callback
        if async_task.task_class != 'Fooocus':
            pipeline.free_everything()
            #model_management.unload_and_free_everything()
            async_task.refiner_model_name = ''
            async_task.refiner_switch = 1.0
            callback_function = callback_comfytask
            if async_task.task_class == 'HyDiT+':
                async_task.base_model_name = 'Alternative/hunyuan_dit_1.2.safetensors'
            elif async_task.task_class == 'Kolors+':
                async_task.base_model_name = default_kolors_base_model_name

        model_management.print_memory_info()

        show_intermediate_results = len(tasks) > 1 or async_task.should_enhance
        persist_image = not async_task.should_enhance or not async_task.save_final_enhanced_image_only


        for current_task_id, task in enumerate(tasks):
            print()
            if getattr(async_task, 'is_comfy_upscale', False) and getattr(async_task, 'is_auto_pag', False):
                status_text = f'Comfy PAG + Upscale {current_task_id + 1}/{async_task.image_quantity}...'
            elif getattr(async_task, 'is_comfy_pag', False) and getattr(async_task, 'is_comfy_auto_upscale', False):
                status_text = f'Comfy PAG + Auto-Upscale {current_task_id + 1}/{async_task.image_quantity}...'
            elif getattr(async_task, 'is_comfy_upscale', False):
                status_text = f'Comfy Upscale {current_task_id + 1}/{async_task.image_quantity}...'
            elif getattr(async_task, 'is_comfy_pag', False):
                status_text = f'Comfy PAG {current_task_id + 1}/{async_task.image_quantity}...'
            else:
                status_text = f'Preparing {async_task.task_class} task {current_task_id + 1}/{async_task.image_quantity}...'

            progressbar(async_task, current_progress, interpret(status_text))
            execution_start_time = time.perf_counter()

            try:
                imgs, img_paths, current_progress = process_task(all_steps,
                    async_task, callback_function, controlnet_canny_path,
                    controlnet_cpds_path, current_task_id,
                    denoising_strength, final_scheduler_name, goals,
                    initial_latent, async_task.steps, switch, task['c'],
                    task['uc'], task, loras, tiled, use_expansion, width,
                    height, current_progress, preparation_steps,
                    async_task.image_quantity, show_intermediate_results,
                    persist_image)

                current_progress = int(preparation_steps + (100 - preparation_steps) / float(all_steps) * async_task.steps * (current_task_id + 1))
                images_to_enhance += imgs

            except model_management.InterruptProcessingException:
                if async_task.last_stop == 'skip':
                    if async_task.task_class == 'Fooocus':
                        del task['c'], task['uc']  # Save memory
                    interpret('User skipped')
                    async_task.last_stop = False
                    continue
                else:
                    interpret('User stopped')
                    break

            if async_task.task_class == 'Fooocus':
                del task['c'], task['uc']  # Save memory
            if getattr(async_task, 'image_times', None):
                gen_time = f'{async_task.image_times[-1]:.2f}'
            else:
                gen_time = ''
            interpret('Generation time in seconds:', gen_time)
            execution_time = time.perf_counter() - execution_start_time
            interpret('Generation and saving time in seconds:', f'{execution_time:.2f}')
            model_management.print_memory_info()


        if not async_task.should_enhance:
            interpret('Enhance mode is not active')
            stop_processing(async_task, processing_start_time)
            return

        progressbar(async_task, current_progress, 'Processing enhance ...')

        active_enhance_tabs = len(async_task.enhance_ctrls)
        should_process_enhance_uov = async_task.enhance_uov_method != flags.disabled.casefold()
        enhance_uov_before = False
        enhance_uov_after = False
        if should_process_enhance_uov:
            active_enhance_tabs += 1
            enhance_uov_before = async_task.enhance_uov_processing_order == flags.enhancement_uov_before
            enhance_uov_after = async_task.enhance_uov_processing_order == flags.enhancement_uov_after
        total_count = len(images_to_enhance) * active_enhance_tabs
        async_task.images_to_enhance_count = len(images_to_enhance)

        base_progress = current_progress
        current_task_id = -1
        done_steps_upscaling = 0
        done_steps_inpainting = 0
        enhance_steps, _, _, _ = apply_overrides(async_task, async_task.original_steps, height, width)
        exception_result = None
        for index, img in enumerate(images_to_enhance):
            async_task.enhance_stats[index] = 0
            enhancement_image_start_time = time.perf_counter()

            last_enhance_prompt = async_task.prompt
            last_enhance_negative_prompt = async_task.negative_prompt

            if enhance_uov_before:
                current_task_id += 1
                persist_image = not async_task.save_final_enhanced_image_only or active_enhance_tabs == 0

                current_task_id, done_steps_inpainting, done_steps_upscaling, img, exception_result = enhance_upscale(
                    all_steps, async_task, base_progress, callback, controlnet_canny_path, controlnet_cpds_path,
                    current_task_id, denoising_strength, done_steps_inpainting, done_steps_upscaling, enhance_steps,
                    async_task.prompt, async_task.negative_prompt, final_scheduler_name, height, img, preparation_steps,
                    switch, tiled, total_count, use_expansion, use_style, use_synthetic_refiner, width, persist_image)
                async_task.enhance_stats[index] += 1

                if exception_result == 'continue':
                    continue
                elif exception_result == 'break':
                    break

            # inpaint for all other tabs
            for enhance_mask_dino_prompt_text, enhance_prompt, enhance_negative_prompt, enhance_mask_model, enhance_mask_cloth_category, enhance_mask_sam_model, enhance_mask_text_threshold, enhance_mask_box_threshold, enhance_mask_sam_max_detections, enhance_inpaint_disable_initial_latent, enhance_inpaint_engine, enhance_inpaint_strength, enhance_inpaint_respective_field, enhance_inpaint_erode_or_dilate, enhance_mask_invert in async_task.enhance_ctrls:
                current_task_id += 1
                current_progress = int(base_progress + (100 - preparation_steps) / float(all_steps) * (done_steps_upscaling + done_steps_inpainting))
                progressbar(async_task, current_progress, f'Preparing enhancement {current_task_id + 1}/{total_count}...')
                enhancement_task_start_time = time.perf_counter()
                is_last_enhance_for_image = (current_task_id + 1) % active_enhance_tabs == 0 and not enhance_uov_after
                persist_image = not async_task.save_final_enhanced_image_only or is_last_enhance_for_image

                enhance_mask_dino_prompt_text = render(enhance_mask_dino_prompt_text, True)
                enhance_prompt = render(enhance_prompt, True)
                enhance_negative_prompt = render(enhance_negative_prompt, True)

                extras = {}
                if enhance_mask_model == 'sam':
                    interpret('Searching for Enhance text:', '"' + enhance_mask_dino_prompt_text + '"')
                elif enhance_mask_model == 'u2net_cloth_seg':
                    extras['cloth_category'] = enhance_mask_cloth_category

                mask, dino_detection_count, sam_detection_count, sam_detection_on_mask_count = generate_mask_from_image(
                    img, mask_model=enhance_mask_model, extras=extras, sam_options=SAMOptions(
                        dino_prompt=enhance_mask_dino_prompt_text,
                        dino_box_threshold=enhance_mask_box_threshold,
                        dino_text_threshold=enhance_mask_text_threshold,
                        dino_erode_or_dilate=async_task.dino_erode_or_dilate,
                        dino_debug=async_task.debugging_dino,
                        max_detections=enhance_mask_sam_max_detections,
                        model_type=enhance_mask_sam_model,
                    ))
                if len(mask.shape) == 3:
                    mask = mask[:, :, 0]

                if int(enhance_inpaint_erode_or_dilate) != 0:
                    mask = erode_or_dilate(mask, enhance_inpaint_erode_or_dilate)

                if enhance_mask_invert:
                    mask = 255 - mask

                if async_task.debugging_enhance_masks_checkbox:
                    async_task.yields.append(['preview', (current_progress, 'Loading...', mask)])
                    yield_result(async_task, mask, current_progress, async_task.black_out_nsfw, False)
                    async_task.enhance_stats[index] += 1

                interpret('Enhance boxes detected;', dino_detection_count)
                interpret('Enhance segments detected in boxes:', sam_detection_count)
                interpret('Enhance segments applied to mask;', sam_detection_on_mask_count)

                if enhance_mask_model == 'sam' and (dino_detection_count == 0 or not async_task.debugging_dino and sam_detection_on_mask_count == 0):
                    interpret(f'[Enhance] No "{enhance_mask_dino_prompt_text}" detected, skipping')
                    continue

                goals_enhance = ['inpaint']

                try:
                    current_progress, img, enhance_prompt_processed, enhance_negative_prompt_processed = process_enhance(
                        all_steps, async_task, callback, controlnet_canny_path, controlnet_cpds_path,
                        current_progress, current_task_id, denoising_strength, enhance_inpaint_disable_initial_latent,
                        enhance_inpaint_engine, enhance_inpaint_respective_field, enhance_inpaint_strength,
                        enhance_prompt, enhance_negative_prompt, final_scheduler_name, goals_enhance, height, img, mask,
                        preparation_steps, enhance_steps, switch, tiled, total_count, use_expansion, use_style,
                        use_synthetic_refiner, width, persist_image=persist_image)
                    async_task.enhance_stats[index] += 1

                    if (should_process_enhance_uov and async_task.enhance_uov_processing_order == flags.enhancement_uov_after
                            and async_task.enhance_uov_prompt_type == flags.enhancement_uov_prompt_type_last_filled):
                        if enhance_prompt_processed != '':
                            last_enhance_prompt = enhance_prompt_processed
                        if enhance_negative_prompt_processed != '':
                            last_enhance_negative_prompt = enhance_negative_prompt_processed

                except model_management.InterruptProcessingException:
                    if async_task.last_stop == 'skip':
                        interpret('User skipped')
                        async_task.last_stop = False
                        continue
                    else:
                        interpret('User stopped')
                        exception_result = 'break'
                        break
                finally:
                    done_steps_inpainting += enhance_steps

                enhancement_task_time = time.perf_counter() - enhancement_task_start_time
                interpret('Enhancement time in seconds:', f'{enhancement_task_time:.2f}')

            if exception_result == 'break':
                break

            if enhance_uov_after:
                current_task_id += 1
                # last step in enhance, always save
                persist_image = True
                current_task_id, done_steps_inpainting, done_steps_upscaling, img, exception_result = enhance_upscale(
                    all_steps, async_task, base_progress, callback, controlnet_canny_path, controlnet_cpds_path,
                    current_task_id, denoising_strength, done_steps_inpainting, done_steps_upscaling, enhance_steps,
                    last_enhance_prompt, last_enhance_negative_prompt, final_scheduler_name, height, img,
                    preparation_steps, switch, tiled, total_count, use_expansion, use_style, use_synthetic_refiner,
                    width, persist_image)
                async_task.enhance_stats[index] += 1

                if exception_result == 'continue':
                    continue
                elif exception_result == 'break':
                    break

            enhancement_image_time = time.perf_counter() - enhancement_image_start_time
            interpret('Enhancement image time in seconds:', f'{enhancement_image_time:.2f}')

        stop_processing(async_task, processing_start_time)
        return

    while True:
        time.sleep(0.01)
        if len(async_tasks) > 0:
            task = async_tasks.pop(0)

            try:
                handler(task)
                if config.default_generate_image_grid:
                    build_image_grid(task)
                task.yields.append(['finish', task.results])
                if task.task_class not in flags.comfy_classes:
                    pipeline.prepare_text_encoder(async_call=True)
            except:
                # MAY NEED TO COMMENT OUT:
                traceback.print_exc()
                task.yields.append(['finish', task.results])
            finally:
                if pid in modules.patch.patch_settings:
                    del modules.patch.patch_settings[pid]
    pass

threading.Thread(target=worker, daemon=True).start()
