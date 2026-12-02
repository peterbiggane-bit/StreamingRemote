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

#define CHANNEL_W 132
#define PPM 6
#define PROGRAM_COUNT 4
#define CHANNEL_COUNT 5
#define TIMELINE_W (180 * PPM)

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
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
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

static void select_program(lv_obj_t *cell, int id)
{
    int row = id / PROGRAM_COUNT;
    int slot = id % PROGRAM_COUNT;

    if (row < 0 || row >= CHANNEL_COUNT ||
        slot < 0 || slot >= PROGRAM_COUNT) return;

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
}

static void program_clicked(lv_event_t *e)
{
    select_program(lv_event_get_target(e), (int)(intptr_t)lv_event_get_user_data(e));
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
    } else if (source == timeline_header) {
        lv_obj_scroll_to_x(timeline_view, lv_obj_get_scroll_x(timeline_header), LV_ANIM_OFF);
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

    if (w != BSP_LCD_H_RES || h != BSP_LCD_V_RES) {
        ESP_LOGE("StreamingRemote", "Unexpected display: %d x %d", w, h);
        return;
    }

    const int margin = 20;
    const int inner_w = w - 2 * margin;
    const int timeline_x = margin + CHANNEL_W + 8;
    const int timeline_w = w - margin - timeline_x;
    const int guide_y = 400;
    const int guide_height = h - guide_y - margin;

    lv_obj_t *brand = txt(screen, "StreamingRemote", margin, 21, inner_w - 190, 38, CYAN);
    lv_obj_set_style_text_font(brand, &lv_font_montserrat_24, 0);
    /* This offline guide has no transport backend. Keep its state outside the scroll views. */
    lv_obj_t *link = txt(screen, LV_SYMBOL_CLOSE "  Disconnected", w - margin - 186, 24, 186, 30, MUTED);
    lv_obj_set_style_text_font(link, &lv_font_montserrat_18, 0);
    lv_obj_set_style_text_align(link, LV_TEXT_ALIGN_RIGHT, 0);

    lv_obj_t *hero = rect(screen, margin, 82, inner_w, 168, HERO, BORDER, 8);
    txt(hero, "SELECTED PROGRAM", 18, 18, inner_w - 36, 24, MUTED);
    preview_title = txt(hero, "", 18, 54, inner_w - 36, 48, WHITE);
    lv_obj_set_style_text_font(preview_title, &lv_font_montserrat_26, 0);
    lv_label_set_long_mode(preview_title, LV_LABEL_LONG_DOT);
    preview_detail = txt(hero, "", 18, 113, inner_w - 36, 32, MUTED);
    lv_obj_set_style_text_font(preview_detail, &lv_font_montserrat_20, 0);

    lv_obj_t *guide_title = txt(screen, "TV guide", margin, 278, inner_w - 200, 42, WHITE);
    lv_obj_set_style_text_font(guide_title, &lv_font_montserrat_26, 0);
    lv_obj_t *schedule = txt(screen, "Demo schedule", w - margin - 180, 284, 180, 30, MUTED);
    lv_obj_set_style_text_font(schedule, &lv_font_montserrat_18, 0);
    lv_obj_set_style_text_align(schedule, LV_TEXT_ALIGN_RIGHT, 0);
    txt(screen, "CHANNEL", margin + 8, guide_y - 40, CHANNEL_W - 10, 24, MUTED);

    timeline_header = lv_obj_create(screen);
    lv_obj_set_pos(timeline_header, timeline_x, guide_y - 48);
    lv_obj_set_size(timeline_header, timeline_w, 40);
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

    /* Leave a glimpse of the next channel below four complete rows. */
    const int row_gap = 8;
    const int stride = (guide_height - 28) / 4;
    const int row_height = stride - row_gap;
#if LV_FONT_MONTSERRAT_24
    const lv_font_t *guide_font = &lv_font_montserrat_24;
#else
    const lv_font_t *guide_font = &lv_font_montserrat_20;
#endif
    channel_view = lv_obj_create(screen);
    lv_obj_set_pos(channel_view, margin, guide_y);
    lv_obj_set_size(channel_view, CHANNEL_W, guide_height);
    lv_obj_set_style_bg_opa(channel_view, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(channel_view, 0, 0);
    lv_obj_set_style_pad_all(channel_view, 0, 0);
    lv_obj_set_scroll_dir(channel_view, LV_DIR_VER);
    lv_obj_set_scrollbar_mode(channel_view, LV_SCROLLBAR_MODE_OFF);

    timeline_view = lv_obj_create(screen);
    lv_obj_set_pos(timeline_view, timeline_x, guide_y);
    lv_obj_set_size(timeline_view, timeline_w, guide_height);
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
            12, (row_height - 34) / 2, CHANNEL_W - 25, 34, WHITE);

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
                channels[i].titles[j], 10, 28,
                cw - 20, 64, WHITE);

            lv_obj_set_style_text_font(program_name, guide_font, 0);
            lv_label_set_long_mode(program_name, LV_LABEL_LONG_DOT);

            if (j == 0) {
                lv_obj_t *badge = rect(cell, 10, row_height - 40, 52, 25, 0x183833, 0, 4);
                txt(badge, "Live", 8, 2, 34, 19, GREEN);
            }

            lv_obj_add_event_cb(cell, program_clicked,
                LV_EVENT_CLICKED,
                (void *)(intptr_t)(i * PROGRAM_COUNT + j));

            if (i == 0 && j == 0) select_program(cell, 0);
            x += cw;
        }
    }

    lv_obj_add_event_cb(channel_view, guide_scroll,
                        LV_EVENT_SCROLL, NULL);
    lv_obj_add_event_cb(timeline_view, guide_scroll,
                        LV_EVENT_SCROLL, NULL);

    lv_obj_add_event_cb(timeline_header, guide_scroll,
                        LV_EVENT_SCROLL, NULL);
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
        const uint32_t capacity = BSP_LCD_H_RES * BSP_LCD_V_RES * 2u + 128u;
        void *pixels = heap_caps_aligned_alloc(64, capacity, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        lv_draw_buf_t draw_buffer = {0};
        lv_draw_buf_t *image = &draw_buffer;

        if (!pixels) {
            error = "psram-allocation";
        } else if (esp_lv_adapter_lock(2000) != ESP_OK) {
            error = "display-lock";
        } else {
            if (lv_draw_buf_init(image, BSP_LCD_H_RES, BSP_LCD_V_RES, LV_COLOR_FORMAT_RGB565,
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
    /* This BSP's default is native portrait with unmodified GT911 coordinates. */
    if (!bsp_display_start()) {
        ESP_LOGE("StreamingRemote", "Display or touch initialization failed");
        return;
    }
    bsp_display_backlight_on();

    if (esp_lv_adapter_lock(-1) != ESP_OK) {
        ESP_LOGE("StreamingRemote", "Could not acquire display lock");
        return;
    }
    create_ui();
    esp_lv_adapter_unlock();
    if (xTaskCreate(screenshot_task, "sr_screenshot", 6144, NULL, 3, NULL) != pdPASS) {
        ESP_LOGE("StreamingRemote", "Screenshot task could not start");
    }
}
