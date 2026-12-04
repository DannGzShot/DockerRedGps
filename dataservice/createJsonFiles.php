#!/usr/bin/php -q
<?php
    ob_start();
    system('ps -fea | grep createJsonFiles.php | grep -v grep | wc -l');
    $cantproc = intval(ob_get_contents());
    ob_end_clean();
    if ($cantproc > 2) {
        echo 'Existen ' . $cantproc . ' procesos corriendo: terminando ejecucion' . PHP_EOL;
        exit;
    }

    define('DIR_DATA', './muestra');
    define('DIR_MUESTRA', './muestra/equipos_json/');
    $loop = true;
    while ($loop) {
        echo "\n" . 'Iniciando ejecución ' . date('Y-m-d') . PHP_EOL;
        $iniTime = getMicrotimeFloat();
        // Se obtienen los archivos con la información de ubicación
        $files = getFiles(DIR_DATA);
        
        if (count($files) > 0) {
            echo 'Obteniendo archivos json a leer...' . PHP_EOL;
            foreach ($files as $file) {
                echo 'Leyendo el archivo ' . $file . ', ';
                $content = file_get_contents($file);
                $content = gzString($content, false);
                $jsonData = json_decode($content, true);

                // if (!unlink($file)) {
                //     echo 'Ocurrió un error al eliminar el archivo ' . $file . PHP_EOL;
                // }
                echo 'total de json a crear: ' . count($jsonData) . ' -> ';
                $counter = 0;
                foreach ($jsonData as $gps => $data) {
                    $newData  = json_encode($data);
                    $filename = DIR_MUESTRA . $gps . '.json';
                    file_put_contents($filename, $newData);
                    $counter++;
                }
                echo 'creados: ' . $counter . PHP_EOL;
            }
        } else {
            echo 'No hay archivos por leer...' . PHP_EOL;
        }
        echo 'Tiempo de ejecución: ' . round(getMicrotimeFloat() - $iniTime, 4) . PHP_EOL;
        esperar(7); // Se esperan 7 segundos antes de la siguiente ejecución
    }

    function getFiles($dir)
    {
        $filenames = [];
        if ($handle = opendir($dir)) {
            while (false !== ($file = readdir($handle)))
            {
                $fn = $dir . '/' . $file;
                if ($file != '.' && $file != '..' && pathinfo($fn, PATHINFO_EXTENSION) == 'json') {
                    $filenames[] = $fn;
                }
            }
            closedir($handle);
            sort($filenames);
        }
        return $filenames;
    }

    function gzString($string, $compress = true)
    {
        if ($compress) { // Se devuelve la cadena compresa
            return gzcompress($string, 7);
        } else { // Se devuelve la cadena original
            return gzuncompress($string);
        }
    }

    function esperar($secs)
    {
        echo PHP_EOL . ' Esperando [' . $secs . ' sec]...';
        for ($i = 1; $i <= $secs; $i++) {
            echo ' ' . $i;
            sleep(1);
        }
        echo "\n";
    }

    function getMicrotimeFloat()
    {
        list($usec, $sec) = explode(' ', microtime());
        return ((float)$usec + (float)$sec);
    }
