<?php
/**
 * Recorre todos los archivos "json" de "last_with_speed" y actualiza los archivos de "equipos_json" con
 * la última fecha si no tienen la llave "last_with_speed"
 *
 * Author Maikel Mayo
 * Creation date 2019-10-03
 * Last update 2019-10-04
 */

const DATA_DIR = '/var/www/html/web/dataservice/';

class UpdateJsons
{
    public function run()
    {
        $lwSpeedDir = DATA_DIR . 'json_last_with_speed';
        $equiposDir = DATA_DIR . 'equipos_json';
        $counter = 0;

        foreach (glob("$lwSpeedDir/*.json") as $speedFile) {
            $equipoFile = str_replace('json_last_with_speed', 'equipos_json', $speedFile);
            if (!file_exists($equipoFile)) {
                continue;
            }

            $equipoJson = @json_decode(@file_get_contents($equipoFile), true);
            if (empty($equipoJson) || !empty($equipoJson['last_with_speed'])) {
                continue;
            }

            $speedJson = @json_decode(@file_get_contents($speedFile), true);
            if (empty($speedJson) || empty($speedJson['fecha']) || empty($speedJson['hora'])) {
                continue;
            }

            $equipoJson['last_with_speed'] = $speedJson['fecha'].' '.$speedJson['hora'];
            file_put_contents($equipoFile, json_encode($equipoJson));

            echo $equipoFile, "\n";
            $counter++;
         }

         echo "Se actualizaron $counter archivos Json de Equipos\n";
    }
}

(new UpdateJsons)->run();
