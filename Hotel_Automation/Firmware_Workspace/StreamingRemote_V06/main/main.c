#include "esp_lv_adapter.h"
#include "esp_heap_caps.h"
#include <stdio.h>
#include "driver/uart.h"
#include <stdint.h>
#include <stdbool.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lvgl.h"
#include "bsp/esp-bsp.h"
#include "bsp/display.h"
#include "bsp_board_extra.h"

#define BG       0x0C111A
#define PANEL    0x151D2B
#define CELL     0x171F2C
#define LIVE_BG  0x1C2737
#define SELECTED 0x203448
#define HERO     0x0B1018
#define CYAN     0x40DDF4
#define WHITE    0xF0F1F3
#define MUTED    0xA9AFB8
#define BORDER   0x222D3D
#define GREEN    0x66F4C3

#define ROW_H 76
#define ROW_GAP 5
#define CHANNEL_W 180
#define PPM 6
#define PROGRAM_COUNT 4
#define CHANNEL_COUNT 5
#define TIMELINE_W (180 * PPM)

static lv_obj_t *status_label;
static lv_obj_t *preview_title;
static lv_obj_t *preview_detail;
static lv_obj_t *selected_cell;
static int selected_program_id = -1;
static lv_obj_t *channel_view;
static lv_obj_t *timeline_view;
static lv_obj_t *timeline_header;
static bool syncing_scroll = false;

typedef struct {
    const char *channel;
    const char *titles[PROGRAM_COUNT];
    int minutes[PROGRAM_COUNT];
} channel_data_t;

static const channel_data_t channels[CHANNEL_COUNT] = {
    {"NBC", {"Evening News", "Local Update", "Prime Time", "Late News"}, {30,30,60,30}},
    {"CBS", {"CBS News", "Featured Program", "Late Show", "News"}, {30,60,30,30}},
    {"FOX", {"Live Sports", "Postgame", "Local News", "Comedy"}, {90,30,30,30}},
    {"PBS", {"Nature", "Documentary", "Arts", "News"}, {60,60,30,30}},
    {"ESPN", {"SportsCenter", "Live Event", "Highlights", "Analysis"}, {30,90,30,30}}
};

static lv_obj_t *rect(lv_obj_t *parent, int x, int y, int w, int h,
                      uint32_t bg, uint32_t border, int radius)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_bg_color(o, lv_color_hex(bg), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_border_color(o, lv_color_hex(border), 0);
    lv_obj_set_style_border_width(o, border ? 1 : 0, 0);
    lv_obj_set_style_radius(o, radius, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    lv_obj_set_style_shadow_width(o, 0, 0);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    return o;
}

static lv_obj_t *txt(lv_obj_t *parent, const char *value,
                     int x, int y, int w, int h, uint32_t color)
{
    lv_obj_t *o = lv_label_create(parent);
    lv_label_set_text(o, value);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_text_color(o, lv_color_hex(color), 0);
    return o;
}

static void program_clicked(lv_event_t *e)
{
    int id = (int)(intptr_t)lv_event_get_user_data(e);
    int row = id / PROGRAM_COUNT;
    int slot = id % PROGRAM_COUNT;

    if (row < 0 || row >= CHANNEL_COUNT ||
        slot < 0 || slot >= PROGRAM_COUNT) return;

    lv_obj_t *cell = lv_event_get_target(e);

    if (selected_cell) {
        int previous_slot = selected_program_id % PROGRAM_COUNT;
        uint32_t previous_bg = (previous_slot == 0) ? LIVE_BG : CELL;

        lv_obj_set_style_border_width(selected_cell, 1, 0);
        lv_obj_set_style_border_color(selected_cell, lv_color_hex(BORDER), 0);
        lv_obj_set_style_bg_color(selected_cell, lv_color_hex(previous_bg), 0);
    }

    selected_cell = cell;
    selected_program_id = id;
    lv_obj_set_style_border_width(cell, 2, 0);
    lv_obj_set_style_border_color(cell, lv_color_hex(CYAN), 0);
    lv_obj_set_style_bg_color(cell, lv_color_hex(SELECTED), 0);

    lv_label_set_text(preview_title, channels[row].titles[slot]);
    lv_label_set_text_fmt(preview_detail,
        "%s  /  %d min",
        channels[row].channel, channels[row].minutes[slot]);

    lv_label_set_text(status_label, "GUIDE SELECTION - DEMO ONLY");
}

static void app_clicked(lv_event_t *e)
{
    const char *app = (const char *)lv_event_get_user_data(e);
    lv_label_set_text_fmt(status_label, "%s SELECTED - DEMO ONLY", app);
}

static void guide_scroll(lv_event_t *e)
{
    if (syncing_scroll) return;

    lv_obj_t *source = lv_event_get_target(e);

    syncing_scroll = true;

    if (source == channel_view) {
        int32_t y = lv_obj_get_scroll_y(channel_view);
        lv_obj_scroll_to_y(timeline_view, y, LV_ANIM_OFF);
    } else if (source == timeline_view) {
        int32_t y = lv_obj_get_scroll_y(timeline_view);
        int32_t x = lv_obj_get_scroll_x(timeline_view);

        lv_obj_scroll_to_y(channel_view, y, LV_ANIM_OFF);
        lv_obj_scroll_to_x(timeline_header, x, LV_ANIM_OFF);
    }

    syncing_scroll = false;
}

static void create_ui(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(BG), 0);
    lv_obj_set_style_bg_opa(screen, LV_OPA_COVER, 0);
    lv_obj_set_style_pad_all(screen, 0, 0);
    lv_obj_clear_flag(screen, LV_OBJ_FLAG_SCROLLABLE);

    int w = lv_display_get_horizontal_resolution(NULL);
    int h = lv_display_get_vertical_resolution(NULL);

    if (w != 1280 || h != 720) {
        ESP_LOGE("StreamingRemote", "Unexpected display: %d x %d", w, h);
        return;
    }

    /* Slim top navigation with compact Now Playing. */
    txt(screen, "STREAMINGREMOTE", 12, 6, 300, 24, CYAN);
    txt(screen, "TV GUIDE   FAVORITES   APPS", 340, 6, 530, 24, WHITE);
    txt(screen, "NOW PLAYING", 1000, 6, 265, 24, GREEN);

    /* Compact cinematic preview: space reserved for real artwork. */
    lv_obj_t *hero = rect(screen, 12, 34, 1256, 108, HERO, BORDER, 6);

    txt(hero, "SELECTED PROGRAM", 16, 9, 420, 22, CYAN);
    preview_title = txt(hero, "Evening News", 16, 33, 740, 36, WHITE);
#if LV_FONT_MONTSERRAT_28
    lv_obj_set_style_text_font(preview_title, &lv_font_montserrat_28, 0);
#else
    lv_obj_set_style_text_font(preview_title, &lv_font_montserrat_24, 0);
#endif
    preview_detail = txt(hero, "NBC  /  30 min",
                         16, 76, 720, 24, MUTED);

    /* Keep right-hand hero clean until artwork is integrated. */

    txt(screen, "CHANNEL", 16, 160, CHANNEL_W, 24, MUTED);

    timeline_header = lv_obj_create(screen);
    lv_obj_set_pos(timeline_header, 202, 156);
    lv_obj_set_size(timeline_header, 1066, 36);
    lv_obj_set_style_bg_opa(timeline_header, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(timeline_header, 0, 0);
    lv_obj_set_style_pad_all(timeline_header, 0, 0);
    lv_obj_set_scroll_dir(timeline_header, LV_DIR_HOR);
    lv_obj_set_scrollbar_mode(timeline_header, LV_SCROLLBAR_MODE_OFF);

    lv_obj_t *ruler = rect(timeline_header, 0, 0, TIMELINE_W, 34, BG, 0, 0);

    const char *times[6] = {
        "7:00 PM", "7:30 PM", "8:00 PM", "8:30 PM", "9:00 PM", "9:30 PM"
    };

    for (int i = 0; i < 6; i++) {
        txt(ruler, times[i], i * 30 * PPM + 8, 5, 130, 23, MUTED);
    }

    /* Four full rows with a narrow bottom margin. */
    const int row_height = 124;
    const int row_gap = 6;
    const int stride = row_height + row_gap;
    const int guide_height = 4 * stride - row_gap;
#if LV_FONT_MONTSERRAT_24
    const lv_font_t *guide_font = &lv_font_montserrat_24;
#else
    const lv_font_t *guide_font = &lv_font_montserrat_20;
#endif
    channel_view = lv_obj_create(screen);
    lv_obj_set_pos(channel_view, 12, 197);
    lv_obj_set_size(channel_view, CHANNEL_W, guide_height);
    lv_obj_set_style_bg_opa(channel_view, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(channel_view, 0, 0);
    lv_obj_set_style_pad_all(channel_view, 0, 0);
    lv_obj_set_scroll_dir(channel_view, LV_DIR_VER);
    lv_obj_set_scrollbar_mode(channel_view, LV_SCROLLBAR_MODE_OFF);

    timeline_view = lv_obj_create(screen);
    lv_obj_set_pos(timeline_view, 202, 197);
    lv_obj_set_size(timeline_view, 1066, guide_height);
    lv_obj_set_style_bg_opa(timeline_view, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(timeline_view, 0, 0);
    lv_obj_set_style_pad_all(timeline_view, 0, 0);
    lv_obj_set_scroll_dir(timeline_view, LV_DIR_ALL);
    lv_obj_set_scrollbar_mode(timeline_view, LV_SCROLLBAR_MODE_OFF);

    /* Five channels in the scrollable demo. */

    lv_obj_t *channel_body = rect(channel_view, 0, 0,
        CHANNEL_W - 2, CHANNEL_COUNT * stride, BG, 0, 0);

    lv_obj_t *timeline_body = rect(timeline_view, 0, 0,
        TIMELINE_W, CHANNEL_COUNT * stride, BG, 0, 0);

    for (int i = 0; i < CHANNEL_COUNT; i++) {
        int y = i * stride;

        lv_obj_t *tile = rect(channel_body, 0, y,
            CHANNEL_W - 3, row_height, PANEL, BORDER, 4);

        lv_obj_t *channel_name = txt(tile, channels[i].channel,
            12, 46, CHANNEL_W - 25, 34, WHITE);

        lv_obj_set_style_text_font(channel_name,
            guide_font, 0);

        int x = 0;

        for (int j = 0; j < PROGRAM_COUNT; j++) {
            int cw = channels[i].minutes[j] * PPM;

            lv_obj_t *cell = lv_button_create(timeline_body);
            lv_obj_set_pos(cell, x, y);
            lv_obj_set_size(cell, cw, row_height);
            lv_obj_set_style_bg_color(cell,
                lv_color_hex(j == 0 ? LIVE_BG : CELL), 0);
            lv_obj_set_style_border_color(cell, lv_color_hex(BORDER), 0);
            lv_obj_set_style_border_width(cell, 1, 0);
            lv_obj_set_style_radius(cell, 3, 0);
            lv_obj_set_style_pad_all(cell, 0, 0);
            lv_obj_set_style_shadow_width(cell, 0, 0);

            lv_obj_t *program_name = txt(cell,
                channels[i].titles[j], 10, 22,
                cw - 20, 64, WHITE);

            lv_obj_set_style_text_font(program_name, guide_font, 0);
            lv_label_set_long_mode(program_name, LV_LABEL_LONG_DOT);

            if (j == 0) {
                lv_obj_t *badge = rect(cell, 10, 92, 44, 22, 0x183833, 0, 4);
                txt(badge, "Live", 8, 2, 34, 19, GREEN);
            }

            lv_obj_add_event_cb(cell, program_clicked,
                LV_EVENT_CLICKED,
                (void *)(intptr_t)(i * PROGRAM_COUNT + j));

            x += cw;
        }
    }

    lv_obj_add_event_cb(channel_view, guide_scroll,
                        LV_EVENT_SCROLL, NULL);
    lv_obj_add_event_cb(timeline_view, guide_scroll,
                        LV_EVENT_SCROLL, NULL);

    /* Status remains available internally, but not visible. */
    status_label = lv_label_create(screen);
    lv_label_set_text(status_label, "V0.6 READY");
    lv_obj_add_flag(status_label, LV_OBJ_FLAG_HIDDEN);
}
static void screenshot_task(void *arg)
{
    (void)arg;
    const uart_port_t port = UART_NUM_0;
    if (!uart_is_driver_installed(port) &&
        uart_driver_install(port, 1024, 2048, 0, NULL, 0) != ESP_OK) {
        ESP_LOGE("StreamingRemote", "Screenshot UART unavailable");
        vTaskDelete(NULL);
        return;
    }

    const char request[] = "SRSHOT\n";
    size_t matched = 0;
    for (;;) {
        uint8_t byte;
        if (uart_read_bytes(port, &byte, 1, pdMS_TO_TICKS(100)) != 1) continue;
        if (byte == '\r') continue;
        if (byte != request[matched]) {
            matched = byte == request[0] ? 1 : 0;
            continue;
        }
        if (++matched < sizeof(request) - 1) continue;
        matched = 0;

        const char *error = NULL;
        const uint32_t capacity = 1280u * 720u * 2u + 128u;
        void *pixels = heap_caps_aligned_alloc(64, capacity, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        lv_draw_buf_t draw_buffer = {0};
        lv_draw_buf_t *image = &draw_buffer;

        if (!pixels) {
            error = "psram-allocation";
        } else if (esp_lv_adapter_lock(2000) != ESP_OK) {
            error = "display-lock";
        } else {
            if (lv_draw_buf_init(image, 1280, 720, LV_COLOR_FORMAT_RGB565,
                                 LV_STRIDE_AUTO, pixels, capacity) != LV_RESULT_OK) {
                error = "draw-buffer-init";
            } else if (lv_snapshot_take_to_draw_buf(lv_screen_active(), LV_COLOR_FORMAT_RGB565,
                                                   image) != LV_RESULT_OK) {
                error = "lvgl-render";
            }
            esp_lv_adapter_unlock();
        }

        if (error) {
            char response[64];
            int length = snprintf(response, sizeof(response), "\nSRSHOT ERROR %s\n", error);
            uart_write_bytes(port, response, length);
            if (pixels) heap_caps_free(pixels);
            continue;
        }

        const unsigned width = image->header.w;
        const unsigned height = image->header.h;
        const unsigned stride = image->header.stride;
        const unsigned row_bytes = width * 2;
        char header[64];
        int length = snprintf(header, sizeof(header), "\nSRSHOT RGB565 %u %u %u\n",
                              width, height, row_bytes * height);
        bool sent = uart_write_bytes(port, header, length) == length;
        for (unsigned y = 0; sent && y < height; ++y) {
            sent = uart_write_bytes(port, image->data + y * stride, row_bytes)
                   == (int)row_bytes;
        }
        if (sent) {
            const char end[] = "\nSRSHOT END\n";
            uart_write_bytes(port, end, sizeof(end) - 1);
        }

        heap_caps_free(pixels);
    }
}

void app_main(void)
{
    bsp_display_cfg_t cfg = {
        .lv_adapter_cfg = ESP_LV_ADAPTER_DEFAULT_CONFIG(),
        .rotation = ESP_LV_ADAPTER_ROTATE_90,
        .tear_avoid_mode = ESP_LV_ADAPTER_TEAR_AVOID_MODE_TRIPLE_PARTIAL,
        .touch_flags = {
            .swap_xy = 1,
            .mirror_x = 1,
            .mirror_y = 0
        }
    };

    bsp_display_start_with_config(&cfg);
    bsp_display_backlight_on();

    bsp_display_lock(-1);
    create_ui();
    bsp_display_unlock();
    if (xTaskCreate(screenshot_task, "sr_screenshot", 6144, NULL, 3, NULL) != pdPASS) {
        ESP_LOGE("StreamingRemote", "Screenshot task could not start");
    }
}
